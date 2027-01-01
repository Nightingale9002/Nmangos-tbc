# Publish a reviewed source snapshot to an already paired foreground build queue.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Queue,
    [Parameter(Mandatory)][string]$Run,
    [Parameter(Mandatory)][string]$Archive,
    [Parameter(Mandatory)][string]$Signer
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$key = [System.Security.Cryptography.CspParameters]::new(24)
$key.KeyContainerName = $Signer
$key.Flags = [System.Security.Cryptography.CspProviderFlags]::UseExistingKey
$rsa = [System.Security.Cryptography.RSACryptoServiceProvider]::new($key)
try {
    $worker = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'PvPBuild.cs')).Replace('@PUBLIC_KEY@', $rsa.ToXmlString($false))
    $installed = [IO.File]::ReadAllText((Join-Path $Queue 'PvPBuild.cs'))
    if ($installed.Replace("`r`n","`n") -cne $worker.Replace("`r`n","`n")) { throw 'Worker or signer mismatch' }
    $sources = [ordered]@{
        'pvp_duel.cpp' = "$PSScriptRoot\pvp_duel.cpp"
        'Util/GameplayClock.h' = "$root\src\shared\Util\GameplayClock.h"
        'json/json.hpp' = "$root\dep\json\json.hpp"
        'fixture.json' = "$Run\fixture.json"
        'script.json' = "$Run\script.json"
    }
    foreach ($name in 'CombatCooldowns','CombatMath','CombatProjectile','CombatRage','SpellEffectDefines','SpellAuraDefines','SpellTargetDefines') {
        $sources["Spells/$name.h"] = "$root\src\game\Spells\$name.h"
    }
    $sources['Movement/LinearSegment.h'] = "$root\src\game\Movement\LinearSegment.h"
    $sources['Combat/CombatTimers.h'] = "$root\src\game\Combat\CombatTimers.h"
    $sources['Combat/CombatReach.h'] = "$root\src\game\Combat\CombatReach.h"
    $sources['playerbot/PvPDuelPosition.h'] = "$root\src\modules\PlayerBots\playerbot\PvPDuelPosition.h"
    $sources['Spells/CombatFrozen.h'] = "$root\src\game\Spells\CombatFrozen.h"
    $id = 'run-' + [guid]::NewGuid().ToString('N').Substring(0,16)
    $local = (New-Item -ItemType Directory -Path (Join-Path $Archive $id)).FullName
    $lines = @($id)
    foreach ($item in $sources.GetEnumerator()) {
        $file = Join-Path $local $item.Key
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($file))
        Copy-Item -LiteralPath $item.Value -Destination $file
        $lines += (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() + ' ' + $item.Key
    }
    $bytes = [Text.Encoding]::ASCII.GetBytes(($lines -join "`n"))
    [IO.File]::WriteAllBytes("$local\inputs.txt", $bytes)
    [IO.File]::WriteAllBytes("$local\inputs.sig", $rsa.SignData($bytes,'SHA256'))
    $remote = Join-Path $Queue $id
    if (Test-Path -LiteralPath $remote) { throw 'Existing build ID' }
    Copy-Item -LiteralPath $local -Destination $remote -Recurse
    foreach ($file in Get-ChildItem -LiteralPath $local -File -Recurse) {
        $dest = $remote + $file.FullName.Substring($local.Length)
        if ((Get-FileHash -LiteralPath $file.FullName).Hash -ne (Get-FileHash -LiteralPath $dest).Hash) {
            throw "Transfer mismatch for $($file.Name)"
        }
    }
    New-Item -ItemType File -Path "$remote\ready" | Out-Null
    Write-Output $id
}
finally {
    $rsa.Dispose()
}
