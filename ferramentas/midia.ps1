# Ajudante do PC Monitor: mídia do Windows (SMTC) e volume do PC.
# Fica rodando: escreve uma linha JSON por segundo com o que está tocando e o volume,
# e lê comandos pela entrada padrão, um por linha:
#   toggle | next | prev | seek <segundos, pode ser negativo> | vol <0-100> | mudo
#   jogo <pid> | voljogo <pid> <0-100> | mudojogo <pid>   (volume só do programa, o mesmo do Mixer do Windows)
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
[ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceCollection { int GetCount(out int n); int Item(int i, out IMMDevice d); }
[ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionManager2 { int GetAudioSessionControl(IntPtr g, int f, out IntPtr c); int GetSimpleAudioVolume(IntPtr g, int f, out IntPtr v); int GetSessionEnumerator(out IAudioSessionEnumerator e); }
[ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionEnumerator { int GetCount(out int n); int GetSession(int i, [MarshalAs(UnmanagedType.IUnknown)] out object s); }
[ComImport, Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionControl2 {
  int GetState(out int s); int GetDisplayName(out IntPtr n); int SetDisplayName(IntPtr n, IntPtr g); int GetIconPath(out IntPtr n); int SetIconPath(IntPtr n, IntPtr g);
  int GetGroupingParam(out Guid g); int SetGroupingParam(IntPtr a, IntPtr g); int RegisterAudioSessionNotification(IntPtr n); int UnregisterAudioSessionNotification(IntPtr n);
  int GetSessionIdentifier(out IntPtr s); int GetSessionInstanceIdentifier(out IntPtr s); int GetProcessId(out int pid);
}
[ComImport, Guid("87CE5498-68D6-44E5-9215-6DA47EF883D8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ISimpleAudioVolume { int SetMasterVolume(float v, ref Guid g); int GetMasterVolume(out float v); int SetMute([MarshalAs(UnmanagedType.Bool)] bool m, ref Guid g); int GetMute([MarshalAs(UnmanagedType.Bool)] out bool m); }
[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int EnumAudioEndpoints(int f, int s, out IMMDeviceCollection d); int GetDefaultAudioEndpoint(int flow, int role, out IMMDevice d); }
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
// Volume de um programa só. Um jogo pode abrir mais de uma sessão de som, ou tocar por outro processo
// com o mesmo nome: todas mudam juntas, em qualquer saída de áudio.
public static class PcmJogo {
  static System.Diagnostics.Process alvo;
  public static int Pid;
  public static void Seguir(int pid) {
    Pid = 0; alvo = null;
    try { alvo = System.Diagnostics.Process.GetProcessById(pid); Pid = pid; } catch (ArgumentException) {}
  }
  public static void Conferir() {
    if (alvo == null) return;
    bool fechou;
    try { fechou = alvo.HasExited; }
    catch { try { System.Diagnostics.Process.GetProcessById(Pid); fechou = false; } catch { fechou = true; } }  // jogo como administrador
    if (fechou) { Pid = 0; alvo = null; }
  }
  static System.Collections.Generic.List<ISimpleAudioVolume> Sessoes() {
    var r = new System.Collections.Generic.List<ISimpleAudioVolume>();
    if (alvo == null) return r;
    var pids = new System.Collections.Generic.HashSet<int>(); pids.Add(Pid);
    foreach (var p in System.Diagnostics.Process.GetProcessesByName(alvo.ProcessName)) { pids.Add(p.Id); p.Dispose(); }
    var e = (IMMDeviceEnumerator)(new MMDeviceEnumeratorCom());
    IMMDeviceCollection c; int n; Marshal.ThrowExceptionForHR(e.EnumAudioEndpoints(0, 1, out c)); c.GetCount(out n);
    for (int i = 0; i < n; i++) {
      IMMDevice d; object o; IAudioSessionEnumerator l; int m;
      if (c.Item(i, out d) != 0) continue;
      var iid = typeof(IAudioSessionManager2).GUID;
      if (d.Activate(ref iid, 23, IntPtr.Zero, out o) != 0) continue;
      if (((IAudioSessionManager2)o).GetSessionEnumerator(out l) != 0) continue;
      l.GetCount(out m);
      for (int k = 0; k < m; k++) {
        object s; int pid;
        if (l.GetSession(k, out s) != 0) continue;
        if (((IAudioSessionControl2)s).GetProcessId(out pid) >= 0 && pids.Contains(pid)) r.Add((ISimpleAudioVolume)s);
      }
    }
    return r;
  }
  // {volume, mudo}, ou null se o programa ainda não abriu som
  public static object[] Ler() {
    var l = Sessoes(); if (l.Count == 0) return null;
    float v; bool m; l[0].GetMasterVolume(out v); l[0].GetMute(out m);
    return new object[] { Math.Round(v * 100f), m };
  }
  public static void Volume(int pid, float v) {
    if (pid != Pid) return;
    var g = Guid.Empty;
    foreach (var s in Sessoes()) { s.SetMasterVolume(Math.Max(0f, Math.Min(1f, v / 100f)), ref g); s.SetMute(false, ref g); }
  }
  public static void Mudo(int pid) {
    if (pid != Pid) return;
    var l = Sessoes(); if (l.Count == 0) return;
    bool m; l[0].GetMute(out m); var g = Guid.Empty;
    foreach (var s in l) s.SetMute(!m, ref g);
  }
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
  try {
    [PcmJogo]::Conferir()
    $o.jogoPid = [PcmJogo]::Pid
    $j = [PcmJogo]::Ler()
    if ($j) { $o.jogoVol = $j[0]; $o.jogoMudo = $j[1] }
  } catch {}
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
    'jogo'   { [PcmJogo]::Seguir([int]$partes[1]) }
    'voljogo'  { $a = $partes[1] -split ' '; [PcmJogo]::Volume([int]$a[0], [float]$a[1]) }
    'mudojogo' { [PcmJogo]::Mudo([int]$partes[1]) }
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
