"""Windows konuşma motorları için PowerShell betikleri (yalnızca standart kütüphane: selfcheck de kullanır).

* OneCore (WinRT SpeechSynthesizer): Ayarlar > Zaman ve dil > Konuşma / dil paketiyle eklenen sesler (Türkçe dahil) buradadır.
* SAPI (System.Speech): yalnızca eski "Desktop" sesleri görür (çoğunlukla David/Zira, İngilizce).
Türkçe Windows'ta Türkçe ses genellikle yalnızca OneCore'da bulunur; bu yüzden önce OneCore denenir.
"""
from __future__ import annotations

import os
from typing import Dict, List, Tuple

ONECORE_NO_VOICE_EXIT = 4                       # betik: istenen dilde OneCore sesi yok

# Tek tırnak kullanılır (komut satırı ayrıştırması için çift tırnak yok); metin ortam değişkeniyle (UTF-16) geçer.
PS_ONECORE = (
    "$ErrorActionPreference='Stop';"
    "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
    "$null=[Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime];"
    "$asTask=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and "
    "$_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0];"
    "function Await($op,$type){ $t=$asTask.MakeGenericMethod($type).Invoke($null,@($op)); $null=$t.Wait(-1); $t.Result };"
    "$v=[Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.Language -like ($env:MASKOT_SPEAK_LANG+'*') } | Select-Object -First 1;"
    "if(-not $v){ [Console]::Out.Write('NO_ONECORE_VOICE'); exit 4 };"
    "$s=New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer;"
    "$s.Voice=$v;"
    "$s.Options.SpeakingRate=[double]::Parse($env:MASKOT_SPEAK_RATE_X,[Globalization.CultureInfo]::InvariantCulture);"
    "$stream=Await ($s.SynthesizeTextToStreamAsync($env:MASKOT_SPEAK_TEXT)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]);"
    "$path=Join-Path ([IO.Path]::GetTempPath()) ('maskot_tts_'+[Guid]::NewGuid().ToString('N')+'.wav');"
    "$net=[System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream);"
    "$fs=[IO.File]::Create($path); $net.CopyTo($fs); $fs.Close(); $net.Close();"
    "try { if($env:MASKOT_SPEAK_DRYRUN){ [Console]::Out.Write('OK:'+$v.DisplayName+':'+(Get-Item $path).Length) } "
    "else { (New-Object System.Media.SoundPlayer $path).PlaySync() } } finally { Remove-Item $path -ErrorAction SilentlyContinue }"
)

# Kurulu OneCore seslerini 'Ad|Dil|True' satırları olarak yazar
LIST_ONECORE_SCRIPT = (
    "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
    "$null=[Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]; "
    "[Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | ForEach-Object { $_.DisplayName + '|' + $_.Language + '|True' }"
)


def powershell_argv(script: str) -> List[str]:
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script]


def onecore_rate(rate: object) -> float:
    """Ayardaki -5..5 hızı WinRT konuşma hızına (0.57..1.76; 1.0 = normal) çevirir."""
    try:
        value = max(-5, min(5, int(float(rate or 0))))
    except (TypeError, ValueError):
        value = 0
    return 1.12 ** value


def onecore_command(text: str, lang: str = "tr", rate: object = 0, dry_run: bool = False) -> Tuple[List[str], Dict[str, str]]:
    env = dict(os.environ, MASKOT_SPEAK_TEXT=text, MASKOT_SPEAK_LANG=(lang or "tr").strip().lower() or "tr",
               MASKOT_SPEAK_RATE_X=f"{onecore_rate(rate):.3f}")
    if dry_run:
        env["MASKOT_SPEAK_DRYRUN"] = "1"                # sesi çalmadan yalnızca sentezi dener (--kontrol için)
    else:
        env.pop("MASKOT_SPEAK_DRYRUN", None)
    return powershell_argv(PS_ONECORE), env
