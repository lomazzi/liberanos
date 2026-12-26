# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Pubblicazione da Windows, senza WSL: chiave di firma (la prima volta), rilascio firmato in dist\,
# pagina pubblica in docs\, commit, repository pubblico, release vX.Y.Z e GitHub Pages.
# Servono Git per Windows (porta con sé openssl e tar) e GitHub CLI (gh), con "gh auth login" già fatto.
#
# uso, da PowerShell nella cartella del progetto:
#   powershell -ExecutionPolicy Bypass -File strumenti\pubblica.ps1 -Repository lomazzi/liberanos
#   ... -SoloRilascio      prepara dist\ e docs\ e si ferma prima di Git e GitHub
#   ... -AttesaPagine 0    non aspetta che GitHub Pages risponda (secondi, predefinito 600)

param(
    [string]$Repository = 'lomazzi/liberanos',
    [string]$Chiave = '',
    [switch]$SoloRilascio,
    [int]$AttesaPagine = 600
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$Radice = Split-Path -Parent $PSScriptRoot
$Utf8 = New-Object System.Text.UTF8Encoding($false)
$SuWindows = ($env:OS -eq 'Windows_NT')
$Openssl = 'openssl'
$Tar = 'tar'
$Versione = ''
$Impronta = ''
$Uscita = Join-Path $Radice 'dist'

function Annuncia([string]$Testo) {
    Write-Host "  [...] $Testo"
}

function Fatto([string]$Testo) {
    Write-Host "  [OK ] $Testo" -ForegroundColor Green
}

function Avvisa([string]$Testo) {
    Write-Host "  [ ! ] $Testo" -ForegroundColor Yellow
}

function Fallisce([string]$Testo) {
    Write-Host "  [ X ] $Testo" -ForegroundColor Red
    exit 1
}

function Leggi([string]$Percorso) {
    return [IO.File]::ReadAllText($Percorso, $Utf8)
}

function Scrivi([string]$Percorso, [string]$Testo) {
    # sempre UTF-8 senza BOM e fine riga LF: gli stessi byte che leggerà il server
    [IO.File]::WriteAllText($Percorso, $Testo.Replace("`r`n", "`n"), $Utf8)
}

function Impronta([string]$Percorso) {
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Percorso).Hash.ToLowerInvariant()
}

function Esegui([string]$Programma, [string[]]$Argomenti, [string]$Errore) {
    # un programma esterno: se esce male ci si ferma con un messaggio chiaro.
    # In Windows PowerShell 5.1, con "Stop", anche una riga su stderr diventerebbe un errore: qui conta solo il codice d'uscita
    $ErrorActionPreference = 'Continue'
    & $Programma @Argomenti
    if ($LASTEXITCODE -ne 0) {
        Fallisce "$Errore (codice $LASTEXITCODE)"
    }
}

function Esegui-Muto([string]$Programma, [string[]]$Argomenti, [string]$Errore) {
    # come Esegui, senza mostrare quello che il programma scrive
    $ErrorActionPreference = 'Continue'
    & $Programma @Argomenti *> $null
    if ($LASTEXITCODE -ne 0) {
        Fallisce "$Errore (codice $LASTEXITCODE)"
    }
}

function Prova([string]$Programma, [string[]]$Argomenti) {
    # vero se il comando riesce; l'uscita non si mostra
    $ErrorActionPreference = 'Continue'
    & $Programma @Argomenti *> $null
    return ($LASTEXITCODE -eq 0)
}

function Trova-Strumenti {
    # openssl e tar di Git per Windows; fuori da Windows (prove) quelli del sistema
    if ($Repository -notmatch '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$') {
        Fallisce "Repository non valido: '$Repository' (forma attesa: utente/nome)"
    }
    $git = Get-Command git -ErrorAction SilentlyContinue
    if (-not $git) {
        Fallisce 'Git per Windows non trovato. Installarlo: winget install --id Git.Git  (poi riaprire PowerShell)'
    }
    if ($SuWindows) {
        $cartella = Split-Path -Parent $git.Source
        $usr = $null
        for ($i = 0; $i -lt 4 -and $cartella; $i++) {
            if (Test-Path (Join-Path $cartella 'usr\bin\openssl.exe')) {
                $usr = Join-Path $cartella 'usr\bin'
                break
            }
            $cartella = Split-Path -Parent $cartella
        }
        if (-not $usr) {
            Fallisce 'openssl di Git per Windows non trovato: reinstallare Git per Windows con le opzioni predefinite'
        }
        $script:Openssl = Join-Path $usr 'openssl.exe'
        $script:Tar = Join-Path $usr 'tar.exe'
    }
    $versioneSsl = (& $script:Openssl version) -join ' '
    # le firme Ed25519 con -rawin ci sono da OpenSSL 3 in poi (anche 4.x)
    if (-not ($versioneSsl -match '^OpenSSL (\d+)\.' -and [int]$Matches[1] -ge 3)) {
        Fallisce "Serve OpenSSL 3 o successivo per le firme Ed25519, trovato: $versioneSsl. Aggiornare Git per Windows."
    }
    if (-not $SoloRilascio) {
        if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
            Fallisce 'GitHub CLI non trovato. Installarlo: winget install --id GitHub.cli  (poi riaprire PowerShell e: gh auth login)'
        }
        if (-not (Prova 'gh' @('auth', 'status'))) {
            Fallisce 'GitHub CLI non ha un accesso attivo: eseguire  gh auth login  e riprovare'
        }
    }
    Fatto "Strumenti: $versioneSsl"
}

function Controlla-Sorgenti {
    # fine riga LF negli script: con CRLF bash si rompe e l'impronta di scarica.sh non tornerebbe più
    $script:Versione = ((Leggi (Join-Path $Radice 'VERSIONE')) -replace '[^0-9.]', '')
    if ($script:Versione -notmatch '^\d+\.\d+\.\d+$') {
        Fallisce "VERSIONE non valida: '$($script:Versione)'"
    }
    $conCrlf = Get-ChildItem -LiteralPath (Join-Path $Radice 'avvio'), (Join-Path $Radice 'controllo') -Filter '*.sh' -File |
        Where-Object { (Leggi $_.FullName).Contains("`r") }
    if ($conCrlf) {
        Fallisce ("Fine riga CRLF in: " + (($conCrlf | ForEach-Object { $_.Name }) -join ', ') +
            ". Riestrarre lo zip (non passare da editor che convertono) e tenere il file .gitattributes.")
    }
    Fatto "Sorgenti di Liberanos $($script:Versione)"
}

function Prepara-Chiave {
    # la prima volta crea la chiave privata (solo per l'utente di Windows) e mette la pubblica in scarica.sh
    if (-not $script:Chiave) {
        $script:Chiave = [IO.Path]::Combine($HOME, '.liberanos', 'firma.pem')
    }
    $pubblica = Join-Path $Radice 'avvio\chiave_pubblica.pem'
    $scarica = Join-Path $Radice 'avvio\scarica.sh'
    if (-not (Test-Path -LiteralPath $script:Chiave)) {
        Annuncia "Creo la chiave di firma in $($script:Chiave)"
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $script:Chiave) | Out-Null
        Esegui $Openssl @('genpkey', '-algorithm', 'ed25519', '-out', $script:Chiave) 'Chiave non creata'
        if ($SuWindows) {
            & icacls $script:Chiave /inheritance:r /grant:r "$($env:USERNAME):(R,W)" | Out-Null
        }
        Fatto 'Chiave di firma creata'
        Avvisa "Ne faccia SUBITO una copia offline (chiavetta, cassaforte): chi ha questo file firma rilasci a nome Suo, chi lo perde non può più aggiornare le installazioni esistenti."
    }
    $derivata = ((& $Openssl pkey -in $script:Chiave -pubout) -join "`n") + "`n"
    if ($LASTEXITCODE -ne 0 -or $derivata -notmatch 'BEGIN PUBLIC KEY') {
        Fallisce "Chiave privata illeggibile: $($script:Chiave)"
    }
    $testo = Leggi $scarica
    if ($testo.Contains('__CHIAVE_PUBBLICA__')) {
        $testo = [regex]::Replace($testo, "(?s)(<<'CHIAVE' \|\| true\n).*?(\nCHIAVE\n)",
            { param($m) $m.Groups[1].Value + $derivata.TrimEnd("`n") + $m.Groups[2].Value })
        Scrivi $scarica $testo
        Scrivi $pubblica $derivata
        Fatto 'Chiave pubblica inserita in avvio\scarica.sh'
    } elseif ((Test-Path -LiteralPath $pubblica) -and ((Leggi $pubblica).Replace("`r`n", "`n") -ne $derivata)) {
        Fallisce 'La chiave privata non corrisponde a quella pubblica già in scarica.sh: firmare con una chiave diversa romperebbe gli aggiornamenti.'
    } else {
        Fatto 'Chiave di firma corrispondente a quella in scarica.sh'
    }
}

function Imposta-Origine {
    # repository e versione dentro scarica.sh, poi la sua impronta nella pagina della riga e nella cartella web
    $scarica = Join-Path $Radice 'avvio\scarica.sh'
    $testo = Leggi $scarica
    $testo = [regex]::Replace($testo, '(?m)^REPOSITORY=".*"$', "REPOSITORY=`"$Repository`"")
    $testo = [regex]::Replace($testo, '(?m)^VERSIONE=".*"$', "VERSIONE=`"$($script:Versione)`"")
    Scrivi $scarica $testo
    $script:Impronta = Impronta $scarica
    $url = "https://github.com/$Repository/releases/download/v$($script:Versione)/scarica.sh"
    Scrivi (Join-Path $Radice 'pagina\riga\impostazioni.js') ("/* Generato da strumenti/crea_rilascio.sh - non modificare a mano */`n" +
        "'use strict';`nconst LIBERANOS_RILASCIO = { versione: '$($script:Versione)', indirizzo: '$url', impronta: '$($script:Impronta)' };`n")
    Scrivi (Join-Path $Radice 'cartella-web\liberanos-installa\impostazioni.php') ("<?php`n/* Generato da strumenti/crea_rilascio.sh - non modificare a mano */`n" +
        "return ['versione' => '$($script:Versione)', 'indirizzo' => '$url', 'impronta' => '$($script:Impronta)'];`n")
    Fatto "scarica.sh per $Repository v$($script:Versione), impronta $($script:Impronta.Substring(0, 16))..."
}

function Copia-File([string]$Da, [string]$A) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $A) | Out-Null
    [IO.File]::Copy($Da, $A, $true)
}

function Prepara-Pagine {
    # la pagina pubblica della riga di avvio, per GitHub Pages (cartella docs del ramo main)
    $pagine = Join-Path $Radice 'docs'
    if (Test-Path -LiteralPath $pagine) {
        Remove-Item -LiteralPath $pagine -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path (Join-Path $pagine 'comune'), (Join-Path $pagine 'lingue\bandiere') | Out-Null
    $riga = Join-Path $Radice 'pagina\riga'
    Scrivi (Join-Path $pagine 'index.html') ((Leggi (Join-Path $riga 'index.html')).Replace('../comune/', 'comune/'))
    Scrivi (Join-Path $pagine 'riga.js') ((Leggi (Join-Path $riga 'riga.js')).Replace("'../../lingue'", "'lingue'"))
    Copia-File (Join-Path $riga 'impostazioni.js') (Join-Path $pagine 'impostazioni.js')
    Get-ChildItem -LiteralPath (Join-Path $Radice 'pagina\comune') -File |
        Where-Object { $_.Extension -in '.css', '.js', '.png', '.ico' } |
        ForEach-Object { Copia-File $_.FullName (Join-Path $pagine "comune\$($_.Name)") }
    Get-ChildItem -LiteralPath (Join-Path $Radice 'lingue') -Filter '*.json' -File |
        ForEach-Object { Copia-File $_.FullName (Join-Path $pagine "lingue\$($_.Name)") }
    Get-ChildItem -LiteralPath (Join-Path $Radice 'lingue\bandiere') -Filter '*.svg' -File -ErrorAction SilentlyContinue |
        ForEach-Object { Copia-File $_.FullName (Join-Path $pagine "lingue\bandiere\$($_.Name)") }
    Scrivi (Join-Path $pagine '.nojekyll') ''
    Fatto 'Pagina pubblica pronta in docs\'
}

function Impacchetta {
    # stesso contenuto del rilascio fatto da Linux: pacchetto .tar.gz, cartella web in .zip, scarica.sh
    Annuncia 'Preparo pacchetto e cartella web'
    $lavoro = Join-Path ([IO.Path]::GetTempPath()) ("liberanos-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
    $nome = "liberanos-$($script:Versione)"
    $base = Join-Path $lavoro $nome
    if (Test-Path -LiteralPath $Uscita) {
        Remove-Item -LiteralPath $Uscita -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $Uscita, $base | Out-Null
    $esclusi = '^(\.git|dist|docs)([\\/]|$)|(^|[\\/])__pycache__([\\/]|$)'
    Get-ChildItem -LiteralPath $Radice -Recurse -File -Force | ForEach-Object {
        $relativo = $_.FullName.Substring($Radice.Length).TrimStart('\', '/')
        if ($relativo -notmatch $esclusi) {
            Copia-File $_.FullName (Join-Path $base $relativo)
        }
    }
    $web = Join-Path $base 'cartella-web\liberanos-installa'
    Get-ChildItem -LiteralPath (Join-Path $Radice 'lingue') -Filter '*.json' -File |
        ForEach-Object { Copia-File $_.FullName (Join-Path $web "lingue\$($_.Name)") }
    foreach ($file in 'liberanos.css', 'icona-liberanos.png', 'favicon.ico') {
        Copia-File (Join-Path $Radice "pagina\comune\$file") (Join-Path $web $file)
    }
    # tar di Git (GNU): proprietario root e ordine fisso; la compressione la fa .NET, senza data nell'intestazione
    $tarFile = Join-Path $lavoro "$nome.tar"
    Push-Location $lavoro
    try {
        Esegui $Tar @('--force-local', '--owner=0', '--group=0', '--numeric-owner', '--sort=name',
            '--mode=u+rwX,go+rX,go-w', '-cf', "$nome.tar", $nome) 'Pacchetto .tar non creato'
    } finally {
        Pop-Location
    }
    $ingresso = [IO.File]::OpenRead($tarFile)
    $uscitaGz = [IO.File]::Create((Join-Path $Uscita "$nome.tar.gz"))
    $gzip = New-Object IO.Compression.GZipStream($uscitaGz, [IO.Compression.CompressionLevel]::Optimal)
    $ingresso.CopyTo($gzip)
    $gzip.Dispose()
    $uscitaGz.Dispose()
    $ingresso.Dispose()
    # zip con separatori "/" (quelli di Windows li rovinerebbero su Linux)
    $zip = [IO.Compression.ZipFile]::Open((Join-Path $Uscita "liberanos-installa-$($script:Versione).zip"), 'Create')
    try {
        Get-ChildItem -LiteralPath $web -Recurse -File | ForEach-Object {
            $voce = 'liberanos-installa/' + $_.FullName.Substring($web.Length).TrimStart('\', '/').Replace('\', '/')
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $_.FullName, $voce, [IO.Compression.CompressionLevel]::Optimal) | Out-Null
        }
    } finally {
        $zip.Dispose()
    }
    Copia-File (Join-Path $Radice 'avvio\scarica.sh') (Join-Path $Uscita 'scarica.sh')
    Remove-Item -LiteralPath $lavoro -Recurse -Force
    Fatto 'Pacchetto, cartella web e scarica.sh in dist\'
}

function Firma {
    # SHA256SUMS con fine riga LF, firmato Ed25519 e subito riverificato con la chiave pubblica
    $nomi = @("liberanos-$($script:Versione).tar.gz", "liberanos-installa-$($script:Versione).zip", 'scarica.sh')
    $righe = foreach ($n in $nomi) { "$(Impronta (Join-Path $Uscita $n))  $n" }
    $somme = Join-Path $Uscita 'SHA256SUMS'
    Scrivi $somme (($righe -join "`n") + "`n")
    $firma = Join-Path $Uscita 'SHA256SUMS.sig'
    Esegui $Openssl @('pkeyutl', '-sign', '-inkey', $script:Chiave, '-rawin', '-in', $somme, '-out', $firma) 'Firma non riuscita'
    Esegui-Muto $Openssl @('pkeyutl', '-verify', '-pubin', '-inkey', (Join-Path $Radice 'avvio\chiave_pubblica.pem'),
        '-rawin', '-in', $somme, '-sigfile', $firma) 'La firma appena fatta non si verifica'
    Fatto 'SHA256SUMS firmato e verificato'
}

function Note-Versione {
    # le note della release sono la voce della versione nel registro
    $registro = Leggi (Join-Path $Radice 'CHANGELOG.md')
    $m = [regex]::Match($registro, "(?ms)^## $([regex]::Escape($script:Versione))\b[^\n]*\n(.*?)(?=^## |\z)")
    $testo = if ($m.Success) { $m.Groups[1].Value.Trim() } else { "Liberanos $($script:Versione)" }
    $testo += "`n`nAvvio: https://$($Repository.Split('/')[0].ToLowerInvariant()).github.io/$($Repository.Split('/')[1])/`n"
    $file = Join-Path ([IO.Path]::GetTempPath()) "liberanos-note-$($script:Versione).md"
    Scrivi $file $testo
    return $file
}

function Pubblica-Codice {
    # commit con l'identità Git di chi pubblica, poi repository pubblico (creato se manca) e push
    $ErrorActionPreference = 'Continue'
    Push-Location $Radice
    try {
        if (-not (Test-Path -LiteralPath (Join-Path $Radice '.git'))) {
            Esegui 'git' @('init', '-b', 'main') 'git init non riuscito'
        }
        if (-not (& git config user.name) -or -not (& git config user.email)) {
            Fallisce 'Git non sa chi firma i commit: git config --global user.name "Nome Cognome" ; git config --global user.email indirizzo@esempio.it'
        }
        Esegui 'git' @('add', '-A') 'git add non riuscito'
        if (& git status --porcelain) {
            Esegui 'git' @('commit', '-q', '-m', "Liberanos $($script:Versione)") 'Commit non riuscito'
            Fatto "Commit: Liberanos $($script:Versione)"
        } else {
            Fatto 'Nessuna modifica da registrare'
        }
        if (Prova 'gh' @('repo', 'view', $Repository)) {
            $visibilita = (& gh repo view $Repository --json visibility -q .visibility 2>$null)
            if ($visibilita -ne 'PUBLIC') {
                Fallisce "Il repository $Repository è ${visibilita}: deve essere pubblico, i server scaricano i rilasci senza credenziali."
            }
            if (-not (Prova 'git' @('remote', 'get-url', 'origin'))) {
                Esegui 'git' @('remote', 'add', 'origin', "https://github.com/$Repository.git") 'Remote non aggiunto'
            }
            Esegui 'git' @('push', '-u', 'origin', 'main') 'Push non riuscito'
        } else {
            Annuncia "Creo il repository pubblico $Repository"
            Esegui 'gh' @('repo', 'create', $Repository, '--public', '--source', $Radice, '--remote', 'origin', '--push',
                '--description', 'Liberanos - la propria chat AI su un proprio server, installata da una procedura guidata') 'Repository non creato'
        }
        Fatto "Codice su https://github.com/$Repository"
    } finally {
        Pop-Location
    }
}

function Controlla-Release {
    # prima di toccare Git: una release esistente non si sovrascrive, i server che l'hanno scaricata ne conoscono le impronte
    $tag = "v$($script:Versione)"
    if ((Prova 'gh' @('repo', 'view', $Repository)) -and (Prova 'gh' @('release', 'view', $tag, '--repo', $Repository))) {
        Fallisce "La release $tag esiste già: per correggere si pubblica una versione nuova (VERSIONE e CHANGELOG.md). Solo se nessuno l'ha ancora usata: gh release delete $tag --repo $Repository --cleanup-tag --yes"
    }
}

function Pubblica-Release {
    $tag = "v$($script:Versione)"
    $note = Note-Versione
    Annuncia "Carico la release $tag"
    $file = Get-ChildItem -LiteralPath $Uscita -File | ForEach-Object { $_.FullName }
    Esegui 'gh' (@('release', 'create', $tag) + $file + @('--repo', $Repository, '--target', 'main', '--title', "Liberanos $($script:Versione)", '--notes-file', $note)) 'Release non creata'
    Remove-Item -LiteralPath $note -Force
    Fatto "Release $tag con $(@($file).Count) file"
}

function Attiva-Pagine {
    # GitHub Pages dal ramo main, cartella docs
    if (Prova 'gh' @('api', "repos/$Repository/pages")) {
        Fatto 'GitHub Pages già attivo'
        return
    }
    Esegui 'gh' @('api', '-X', 'POST', "repos/$Repository/pages", '-f', 'source[branch]=main', '-f', 'source[path]=/docs', '--silent') 'GitHub Pages non attivato'
    Fatto 'GitHub Pages attivato (ramo main, cartella /docs)'
}

function Verifica-Pubblicazione {
    # scarica.sh dalla release deve avere l'impronta scritta nella pagina; la pagina deve rispondere
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $url = "https://github.com/$Repository/releases/download/v$($script:Versione)/scarica.sh"
    $prova = Join-Path ([IO.Path]::GetTempPath()) 'liberanos-scarica-prova.sh'
    try {
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $prova
        if ((Impronta $prova) -eq $script:Impronta) {
            Fatto 'scarica.sh scaricato dalla release: impronta corretta'
        } else {
            Fallisce "scarica.sh nella release ha un'impronta diversa da quella della pagina"
        }
        Remove-Item -LiteralPath $prova -Force
    } catch {
        Avvisa "scarica.sh non ancora raggiungibile ($url): riprovare fra qualche minuto"
    }
    $proprietario = $Repository.Split('/')[0].ToLowerInvariant()
    $pagina = "https://$proprietario.github.io/$($Repository.Split('/')[1])/"
    Write-Host -NoNewline "  [...] Attendo GitHub Pages (la prima volta qualche minuto) "
    for ($i = 0; $i -lt [math]::Ceiling($AttesaPagine / 10); $i++) {
        try {
            $risposta = Invoke-WebRequest -UseBasicParsing -Uri ($pagina + 'impostazioni.js') -TimeoutSec 10
            if ($risposta.Content -match $script:Impronta) {
                Write-Host ''
                Fatto "Pagina della riga di avvio: $pagina"
                return
            }
        } catch {
            # non ancora pubblicata
        }
        Write-Host -NoNewline '.'
        Start-Sleep -Seconds 10
    }
    Write-Host ''
    Avvisa "La pagina non risponde ancora: $pagina (Settings > Pages del repository mostra lo stato)"
}

Write-Host ''
Write-Host '  Liberanos - pubblicazione'
Write-Host '  ------------------------------------------------------------'
Trova-Strumenti
Controlla-Sorgenti
Prepara-Chiave
Imposta-Origine
Prepara-Pagine
Impacchetta
Firma
if ($SoloRilascio) {
    Fatto "Rilascio pronto in $Uscita (Git e GitHub non toccati)"
    exit 0
}
Controlla-Release
Pubblica-Codice
Pubblica-Release
Attiva-Pagine
Verifica-Pubblicazione
Write-Host '  ------------------------------------------------------------'
Write-Host "  Pubblicato: https://github.com/$Repository/releases/tag/v$($script:Versione)"
