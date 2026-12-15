# Ajudante do PC Monitor: mídia do Windows (SMTC) e volume do PC.
# Fica rodando: escreve uma linha JSON por segundo com o que está tocando e o volume,
# e lê comandos pela entrada padrão, um por linha:
#   toggle | next | prev | seek <segundos, pode ser negativo> | vol <0-100> | mudo
# Não precisa de nada instalado: usa as APIs do próprio Windows 10/11.

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } |
  Select-Object -First 1
function Esperar($op, [Type]$tipo) {
  $t = $asTask.MakeGenericMethod($tipo).Invoke($null, @($op))
  if (-not $t.Wait(3000)) { return $null }
  $t.Result
}
[void][Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$tipoGer = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]
$tipoProps = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]

Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
[ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {
  int RegisterControlChangeNotify(IntPtr p); int UnregisterControlChangeNotify(IntPtr p);
  int GetChannelCount(out uint c);
  int SetMasterVolumeLevel(float l, ref Guid g); int SetMasterVolumeLevelScalar(float l, ref Guid g);
  int GetMasterVolumeLevel(out float l); int GetMasterVolumeLevelScalar(out float l);
  int SetChannelVolumeLevel(uint ch, float l, ref Guid g); int SetChannelVolumeLevelScalar(uint ch, float l, ref Guid g);
  int GetChannelVolumeLevel(uint ch, out float l); int GetChannelVolumeLevelScalar(uint ch, out float l);
  int SetMute([MarshalAs(UnmanagedType.Bool)] bool m, ref Guid g); int GetMute([MarshalAs(UnmanagedType.Bool)] out bool m);
}
[ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice { int Activate(ref Guid id, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o); }
[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int EnumAudioEndpoints(int f, int s, out IntPtr d); int GetDefaultAudioEndpoint(int flow, int role, out IMMDevice d); }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorCom {}
public static class PcmAudio {
  static IAudioEndpointVolume Vol() {
    var e = (IMMDeviceEnumerator)(new MMDeviceEnumeratorCom());
    IMMDevice d; Marshal.ThrowExceptionForHR(e.GetDefaultAudioEndpoint(0, 1, out d));
    var iid = typeof(IAudioEndpointVolume).GUID; object o;
    Marshal.ThrowExceptionForHR(d.Activate(ref iid, 23, IntPtr.Zero, out o));
    return (IAudioEndpointVolume)o;
  }
  public static float GetVolume() { float v; Vol().GetMasterVolumeLevelScalar(out v); return v * 100f; }
  public static void SetVolume(float v) { var g = Guid.Empty; Vol().SetMasterVolumeLevelScalar(Math.Max(0f, Math.Min(1f, v / 100f)), ref g); }
  public static bool GetMute() { bool m; Vol().GetMute(out m); return m; }
  public static void SetMute(bool m) { var g = Guid.Empty; Vol().SetMute(m, ref g); }
}
// Lê a entrada padrão numa thread própria: Console.In.ReadLineAsync trava o laço no PowerShell 5.1.
public static class PcmEntrada {
  public static System.Collections.Concurrent.ConcurrentQueue<string> Fila = new System.Collections.Concurrent.ConcurrentQueue<string>();
  public static volatile bool Fim;
  public static void Iniciar() {
    var t = new System.Threading.Thread(() => {
      string l;
      while ((l = Console.In.ReadLine()) != null) Fila.Enqueue(l);
      Fim = true;
    });
    t.IsBackground = true;
    t.Start();
  }
}
'@

$ger = Esperar ($tipoGer::RequestAsync()) $tipoGer

function Estado {
  $o = [ordered]@{ ts = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }
  try { $o.volume = [math]::Round([PcmAudio]::GetVolume()); $o.mudo = [PcmAudio]::GetMute() } catch { $o.volume = $null }
  $s = $ger.GetCurrentSession()
  if ($s) {
    $o.app = $s.SourceAppUserModelId
    $info = $s.GetPlaybackInfo()
    $o.estado = "$($info.PlaybackStatus)"
    $c = $info.Controls
    $o.podePausar = $c.IsPauseEnabled -or $c.IsPlayEnabled
    $o.podeProx = $c.IsNextEnabled
    $o.podeAnt = $c.IsPreviousEnabled
    $o.podeBuscar = $c.IsPlaybackPositionEnabled
    try {
      $p = Esperar ($s.TryGetMediaPropertiesAsync()) $tipoProps
      if ($p) { $o.titulo = $p.Title; $o.artista = $p.Artist; $o.album = $p.AlbumTitle }
    } catch {}
    $tl = $s.GetTimelineProperties()
    $fim = $tl.EndTime.TotalSeconds
    if ($fim -gt 0) {
      $pos = $tl.Position.TotalSeconds
      if ($o.estado -eq 'Playing') { $pos += ([DateTimeOffset]::Now - $tl.LastUpdatedTime).TotalSeconds }
      $o.pos = [math]::Round([math]::Min($pos, $fim), 1); $o.dur = [math]::Round($fim, 1)
    }
  }
  $o | ConvertTo-Json -Compress
}

function Comando([string]$linha) {
  $partes = $linha.Trim() -split '\s+', 2
  $s = $ger.GetCurrentSession()
  switch ($partes[0]) {
    'toggle' { if ($s) { [void](Esperar ($s.TryTogglePlayPauseAsync()) ([bool])) } }
    'next'   { if ($s) { [void](Esperar ($s.TrySkipNextAsync()) ([bool])) } }
    'prev'   { if ($s) { [void](Esperar ($s.TrySkipPreviousAsync()) ([bool])) } }
    'seek'   {
      if ($s) {
        $tl = $s.GetTimelineProperties()
        $pos = $tl.Position.TotalSeconds
        if ("$($s.GetPlaybackInfo().PlaybackStatus)" -eq 'Playing') { $pos += ([DateTimeOffset]::Now - $tl.LastUpdatedTime).TotalSeconds }
        $alvo = [math]::Max(0, $pos + [double]$partes[1])
        [void](Esperar ($s.TryChangePlaybackPositionAsync([long]($alvo * 10000000))) ([bool]))
      }
    }
    'vol'    { [PcmAudio]::SetVolume([float]$partes[1]); if ([PcmAudio]::GetMute()) { [PcmAudio]::SetMute($false) } }
    'mudo'   { [PcmAudio]::SetMute(-not [PcmAudio]::GetMute()) }
  }
}

[PcmEntrada]::Iniciar()
$proximo = [DateTime]::MinValue
while ($true) {
  $linha = $null
  while ([PcmEntrada]::Fila.TryDequeue([ref]$linha)) {
    try { Comando $linha } catch { [Console]::Out.WriteLine((@{ erro = "$_" } | ConvertTo-Json -Compress)) }
    $proximo = [DateTime]::MinValue           # responde na hora depois de um comando
  }
  if ([PcmEntrada]::Fim) { break }            # o painel fechou: sai junto
  if ([DateTime]::Now -ge $proximo) {
    try { [Console]::Out.WriteLine((Estado)) } catch { [Console]::Out.WriteLine((@{ erro = "$_" } | ConvertTo-Json -Compress)) }
    [Console]::Out.Flush()
    $proximo = [DateTime]::Now.AddSeconds(1)
  }
  Start-Sleep -Milliseconds 120
}
