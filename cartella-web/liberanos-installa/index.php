<?php
/*
 * LIBERANOS-CARTELLA-WEB
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 *
 * Installazione dalla cartella web di un sito già esistente (solo nginx, solo https).
 * Questa pagina non esegue comandi: prova la proprietà, raccoglie le due conferme e mostra lo stato
 * che il comando eseguito come root scrive nella cartella dati.
 */
declare(strict_types=1);

const LINGUA_BASE = 'it';
const RIGHE_AVVISO = 5;
const NOMI_STATO = ['richiesta.json', 'conferma.json', 'stato.json', 'visto.json'];

$impostazioni = is_file(__DIR__ . '/impostazioni.php') ? (array) require __DIR__ . '/impostazioni.php' : [];

function e(string $testo): string
{
    return htmlspecialchars($testo, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function in_https(): bool
{
    // dietro un proxy che termina TLS vale anche X-Forwarded-Proto, ma solo se arriva da 127.0.0.1
    if (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off') {
        return true;
    }
    $locale = in_array($_SERVER['REMOTE_ADDR'] ?? '', ['127.0.0.1', '::1'], true);
    return $locale && strtolower($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '') === 'https';
}

function leggi_json_file(string $percorso): ?array
{
    if (!is_file($percorso) || is_link($percorso) || filesize($percorso) > 65536) {
        return null;
    }
    $dati = json_decode((string) file_get_contents($percorso), true);
    return is_array($dati) ? $dati : null;
}

/* ------------------------------------------------------------------ lingue */

function elenco_lingue(): array
{
    // stesse regole della pagina in JavaScript: l'italiano c'è sempre
    $elenco = leggi_json_file(__DIR__ . '/lingue/elenco.json') ?? [];
    $buone = [];
    foreach ($elenco as $voce) {
        if (is_array($voce) && preg_match('/^[a-z]{2,3}(-[A-Za-z]{2,4})?$/', (string) ($voce['codice'] ?? ''))
            && is_file(__DIR__ . '/lingue/' . $voce['codice'] . '.json')) {
            $buone[$voce['codice']] = ['nome' => (string) ($voce['nome'] ?? $voce['codice']), 'bandiera' => (string) ($voce['bandiera'] ?? $voce['codice'])];
        }
    }
    return $buone ?: [LINGUA_BASE => ['nome' => 'Italiano', 'bandiera' => 'it']];
}

function scegli_lingua(array $lingue): string
{
    $richiesta = (string) ($_GET['lingua'] ?? '');
    if (isset($lingue[$richiesta])) {
        $_SESSION['lingua'] = $richiesta;
    }
    if (isset($_SESSION['lingua'], $lingue[$_SESSION['lingua']])) {
        return $_SESSION['lingua'];
    }
    foreach (explode(',', (string) ($_SERVER['HTTP_ACCEPT_LANGUAGE'] ?? '')) as $parte) {
        $codice = strtolower(substr(trim($parte), 0, 2));
        if (isset($lingue[$codice])) {
            return $codice;
        }
    }
    return LINGUA_BASE;
}

function t(string $chiave, array $parametri = []): string
{
    // chiave mancante -> italiano -> la chiave stessa
    static $testi = null, $base = null;
    if ($testi === null) {
        $base = leggi_json_file(__DIR__ . '/lingue/' . LINGUA_BASE . '.json') ?? [];
        $testi = leggi_json_file(__DIR__ . '/lingue/' . $GLOBALS['lingua'] . '.json') ?? $base;
    }
    $modello = (string) ($testi[$chiave] ?? $base[$chiave] ?? $chiave);
    return preg_replace_callback('/\{(\w+)\}/', static fn ($m) => array_key_exists($m[1], $parametri) ? (string) $parametri[$m[1]] : $m[0], $modello);
}

function bandiera(string $codice): string
{
    $disegni = [
        'it' => '<svg class="bandiera" width="22" height="15" viewBox="0 0 3 2" preserveAspectRatio="none" aria-hidden="true"><rect width="1" height="2" fill="#009246"/><rect x="1" width="1" height="2" fill="#fff"/><rect x="2" width="1" height="2" fill="#CE2B37"/></svg>',
        'fr' => '<svg class="bandiera" width="22" height="15" viewBox="0 0 3 2" preserveAspectRatio="none" aria-hidden="true"><rect width="1" height="2" fill="#0055A4"/><rect x="1" width="1" height="2" fill="#fff"/><rect x="2" width="1" height="2" fill="#EF4135"/></svg>',
        'de' => '<svg class="bandiera" width="22" height="15" viewBox="0 0 5 3" preserveAspectRatio="none" aria-hidden="true"><rect width="5" height="1" fill="#000"/><rect y="1" width="5" height="1" fill="#D00"/><rect y="2" width="5" height="1" fill="#FFCE00"/></svg>',
        'gb' => '<svg class="bandiera" width="22" height="15" viewBox="0 0 60 30" preserveAspectRatio="none" aria-hidden="true"><rect width="60" height="30" fill="#012169"/><path d="M0 0 L60 30 M60 0 L0 30" stroke="#fff" stroke-width="6"/><path d="M0 0 L60 30 M60 0 L0 30" stroke="#C8102E" stroke-width="2"/><path d="M30 0 V30 M0 15 H60" stroke="#fff" stroke-width="10"/><path d="M30 0 V30 M0 15 H60" stroke="#C8102E" stroke-width="6"/></svg>',
    ];
    if (isset($disegni[$codice])) {
        return $disegni[$codice];
    }
    if (preg_match('/^[a-z]{2,3}$/', $codice) && is_file(__DIR__ . '/lingue/bandiere/' . $codice . '.svg')) {
        return '<img class="bandiera" width="22" height="15" alt="" src="lingue/bandiere/' . e($codice) . '.svg">';
    }
    return '<svg class="bandiera" width="22" height="15" viewBox="0 0 22 15" aria-hidden="true"><circle cx="11" cy="7.5" r="6" fill="none" stroke="#4A5565" stroke-width="1.4"/></svg>';
}

/* ------------------------------------------------------------------ sessione, gettone, cartella dati */

function avvia_sessione(): void
{
    $percorso = rtrim(str_replace('\\', '/', dirname($_SERVER['SCRIPT_NAME'] ?? '/')), '/') . '/';
    session_name('liberanos_installa');
    session_set_cookie_params(['lifetime' => 0, 'path' => $percorso, 'secure' => in_https(), 'httponly' => true, 'samesite' => 'Strict']);
    session_start();
    if (empty($_SESSION['modulo'])) {
        $_SESSION['modulo'] = bin2hex(random_bytes(16));
    }
}

function cartella_dati(?string $gettone = null): ?string
{
    $gettone ??= $_SESSION['gettone'] ?? null;
    if (!is_string($gettone) || !preg_match('/^[a-f0-9]{32}$/', $gettone)) {
        return null;
    }
    return __DIR__ . '/.liberanos-' . substr(hash('sha256', $gettone), 0, 24);
}

function stato_root(): ?array
{
    $cartella = cartella_dati();
    return $cartella ? leggi_json_file($cartella . '/stato.json') : null;
}

function scrivi_dati(string $nome, array $dati): bool
{
    $cartella = cartella_dati();
    if ($cartella === null || !in_array($nome, NOMI_STATO, true)) {
        return false;
    }
    if (!is_dir($cartella) && !mkdir($cartella, 0700) && !is_dir($cartella)) {
        return false;
    }
    $provvisorio = $cartella . '/.' . $nome . '.' . bin2hex(random_bytes(4));
    if (file_put_contents($provvisorio, json_encode($dati, JSON_UNESCAPED_UNICODE), LOCK_EX) === false) {
        return false;
    }
    @chmod($provvisorio, 0644);
    return rename($provvisorio, $cartella . '/' . $nome);
}

function pulisci_vecchie_richieste(): void
{
    // un solo tentativo per volta: le cartelle dati di gettoni precedenti si tolgono, file noti soltanto
    $attuale = cartella_dati();
    foreach (glob(__DIR__ . '/.liberanos-*', GLOB_ONLYDIR) ?: [] as $cartella) {
        if ($cartella === $attuale || is_link($cartella)) {
            continue;
        }
        foreach (NOMI_STATO as $nome) {
            @unlink($cartella . '/' . $nome);
        }
        @rmdir($cartella);
    }
}

function nuovo_file_prova(): string
{
    $alfabeto = 'abcdefghjkmnpqrstuvwxyz23456789';
    $nome = '';
    for ($i = 0; $i < 8; $i++) {
        $nome .= $alfabeto[random_int(0, strlen($alfabeto) - 1)];
    }
    return 'liberanos-' . $nome . '.txt';
}

/* ------------------------------------------------------------------ controllo dal PHP (parziale: il completo lo fa root) */

function controllo_php(): array
{
    $voci = [];
    $voci[] = in_https() ? ['ok', 'cartella.https.ok', []] : ['blocco', 'cartella.https.blocco', []];
    $programma = (string) ($_SERVER['SERVER_SOFTWARE'] ?? '');
    if (stripos($programma, 'nginx') !== false) {
        $voci[] = ['ok', 'cartella.web.nginx', []];
    } elseif ($programma === '') {
        $voci[] = ['adatta', 'cartella.web.sconosciuto', []];
    } else {
        $voci[] = ['blocco', 'cartella.web.altro', ['programma' => preg_replace('/[^\w .\/-]/', '', substr($programma, 0, 40))]];
    }
    $sistema = @file_get_contents('/etc/os-release');
    if ($sistema === false) {
        $voci[] = ['adatta', 'cartella.sistema.non_leggibile', []];
    } else {
        preg_match('/^ID="?([a-z]+)"?$/m', $sistema, $id);
        preg_match('/^VERSION_ID="?([0-9.]+)"?$/m', $sistema, $versione);
        $chiave = ($id[1] ?? '') . ':' . ($versione[1] ?? '');
        $nome = trim(ucfirst($id[1] ?? '?') . ' ' . ($versione[1] ?? ''));
        $voci[] = in_array($chiave, ['ubuntu:24.04', 'ubuntu:26.04', 'debian:12', 'debian:13'], true)
            ? ['ok', 'cartella.sistema.ok', ['nome' => $nome]]
            : ['blocco', 'cartella.sistema.blocco', ['nome' => $nome]];
    }
    $memoria = @file_get_contents('/proc/meminfo');
    if ($memoria !== false && preg_match('/^MemAvailable:\s+(\d+)/m', $memoria, $libera)) {
        $mb = intdiv((int) $libera[1], 1024);
        $voci[] = $mb >= 1700 ? ['ok', 'cartella.memoria.ok', ['mb' => $mb]] : ['blocco', 'cartella.memoria.blocco', ['mb' => $mb]];
    } else {
        $voci[] = ['adatta', 'cartella.memoria.non_leggibile', []];
    }
    $liberi = @disk_free_space(__DIR__);
    if ($liberi !== false) {
        $gb = (int) floor($liberi / 1073741824);
        $voci[] = $gb >= 15 ? ['ok', 'cartella.disco.ok', ['gb' => $gb]] : ['blocco', 'cartella.disco.blocco', ['gb' => $gb]];
    }
    foreach (['/usr/local/cpanel', '/usr/local/psa', '/home/clp', '/usr/local/hestia', '/usr/local/directadmin', '/www/server/panel', '/usr/local/CyberCP'] as $pannello) {
        if (@file_exists($pannello)) {
            $voci[] = ['blocco', 'cartella.pannello', ['percorso' => $pannello]];
            break;
        }
    }
    if (strpos(__DIR__, "'") !== false) {
        $voci[] = ['blocco', 'cartella.percorso_apice', []];
    }
    return $voci;
}

function ha_blocchi(array $voci): bool
{
    foreach ($voci as $voce) {
        if ($voce[0] === 'blocco') {
            return true;
        }
    }
    return false;
}

function testo_avviso(): string
{
    $righe = [t('consenso.avviso.titolo')];
    for ($i = 1; $i <= RIGHE_AVVISO; $i++) {
        $righe[] = t('consenso.avviso.' . $i);
    }
    return implode("\n", $righe) . "\n";
}

function comando_root(array $impostazioni): array
{
    // il percorso va tra apici singoli: per questo un apice nel percorso blocca (vedi controllo_php)
    $cartella = realpath(__DIR__) ?: __DIR__;
    $argomenti = "--cartella-web '" . $cartella . "' --gettone '" . $_SESSION['gettone'] . "'";
    $comandi = [];
    $indirizzo = (string) ($impostazioni['indirizzo'] ?? '');
    $impronta = (string) ($impostazioni['impronta'] ?? '');
    if (preg_match('#^https://github\.com/[^\s\']+/scarica\.sh$#', $indirizzo) && preg_match('/^[a-f0-9]{64}$/', $impronta)) {
        $comandi['rete'] = "command -v curl >/dev/null || { apt-get -o DPkg::Lock::Timeout=600 update -qq && apt-get -o DPkg::Lock::Timeout=600 install -y -qq curl ca-certificates; }; "
            . "curl -fsSL -o /tmp/liberanos-scarica.sh '" . $indirizzo . "' && echo '" . $impronta
            . "  /tmp/liberanos-scarica.sh' | sha256sum -c --quiet && bash /tmp/liberanos-scarica.sh " . $argomenti;
    }
    $versione = preg_replace('/[^0-9.]/', '', (string) ($impostazioni['versione'] ?? ''));
    $comandi['locale'] = 'bash /root/liberanos-' . $versione . '/avvio/avvia.sh ' . $argomenti;
    return $comandi;
}

/* ------------------------------------------------------------------ azioni */

function rispondi_json(array $dati): never
{
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($dati, JSON_UNESCAPED_UNICODE);
    exit;
}

function torna(): never
{
    header('Location: ' . strtok((string) ($_SERVER['REQUEST_URI'] ?? './'), '?'), true, 303);
    exit;
}

function stato_per_pagina(): array
{
    // solo ciò che serve a decidere se ricaricare e a mostrare il passo in corso
    $stato = stato_root();
    if ($stato === null) {
        return ['fase' => 'attesa_comando', 'passo' => ''];
    }
    $fase = preg_replace('/[^a-z_]/', '', (string) ($stato['fase'] ?? ''));
    $passo = '';
    $avanzamento = $stato['avanzamento'] ?? null;
    if (is_array($avanzamento) && (int) ($avanzamento['passo'] ?? 0) > 0) {
        $passo = t('rapporto.passo', ['passo' => (int) $avanzamento['passo'], 'totale' => (int) ($avanzamento['totale'] ?? 0),
            'nome' => t((string) ($avanzamento['chiave'] ?? ''))]);
    }
    if ($fase === 'pronta') {
        scrivi_dati('visto.json', ['visto' => true, 'quando' => time()]);
    }
    return ['fase' => $fase, 'passo' => $passo];
}

function gestisci_post(array $impostazioni): void
{
    if (!hash_equals($_SESSION['modulo'], (string) ($_POST['modulo'] ?? ''))) {
        $_SESSION['errore'] = 'cartella.errore.modulo';
        torna();
    }
    $azione = (string) ($_POST['azione'] ?? '');
    if ($azione === 'ricomincia') {
        $lingua = $_SESSION['lingua'] ?? null;
        $_SESSION = ['modulo' => bin2hex(random_bytes(16)), 'lingua' => $lingua];
        session_regenerate_id(true);
        torna();
    }
    if ($azione === 'proprieta') {
        $nome = (string) ($_SESSION['file_prova'] ?? '');
        if ($nome !== '' && is_file(__DIR__ . '/' . $nome) && !is_link(__DIR__ . '/' . $nome)) {
            session_regenerate_id(true);
            $_SESSION['proprietario'] = true;
            @unlink(__DIR__ . '/' . $nome);
        } else {
            $_SESSION['errore'] = 'cartella.proprieta.non_trovato';
        }
        torna();
    }
    if (empty($_SESSION['proprietario'])) {
        torna();
    }
    if ($azione === 'conferma1') {
        if (ha_blocchi(controllo_php()) || empty($_POST['accetto'])) {
            $_SESSION['errore'] = 'cartella.errore.conferma1';
            torna();
        }
        $_SESSION['gettone'] = bin2hex(random_bytes(16));
        pulisci_vecchie_richieste();
        $scritto = scrivi_dati('richiesta.json', [
            'versione' => 1,
            'conferma1' => true,
            'conferma1_quando' => time(),
            'lingua' => $GLOBALS['lingua'],
            'indirizzo' => substr((string) ($_SERVER['REMOTE_ADDR'] ?? ''), 0, 64),
            'impronta_avviso' => hash('sha256', testo_avviso()),
        ]);
        if (!$scritto) {
            unset($_SESSION['gettone']);
            $_SESSION['errore'] = 'cartella.errore.scrittura';
        }
        torna();
    }
    if ($azione === 'conferma2') {
        $stato = stato_root();
        if (($stato['fase'] ?? '') !== 'attesa_conferma') {
            torna();
        }
        $parola = trim((string) ($_POST['parola'] ?? ''));
        $dominio = strtolower(trim((string) ($_POST['dominio'] ?? '')));
        $serve_dominio = (($stato['controllo']['dettagli']['server_web'] ?? '') === 'nginx');
        $dominio_valido = (bool) preg_match('/^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/', $dominio);
        if (empty($_POST['backup']) || $parola !== t('consenso.parola') || ($serve_dominio && !$dominio_valido)) {
            $_SESSION['errore'] = $parola !== t('consenso.parola') ? 'cartella.errore.parola' : ($serve_dominio && !$dominio_valido ? 'cartella.errore.dominio' : 'cartella.errore.conferma2');
            $_SESSION['dominio_inserito'] = substr($dominio, 0, 253);
            torna();
        }
        $richiesta = leggi_json_file(cartella_dati() . '/richiesta.json') ?? [];
        scrivi_dati('conferma.json', [
            'conferma2' => true,
            'conferma2_quando' => max(time(), (int) ($richiesta['conferma1_quando'] ?? 0)),
            'parola' => $parola,
            'dominio' => $serve_dominio ? $dominio : '',
        ]);
        torna();
    }
    torna();
}

/* ------------------------------------------------------------------ disegno */

function voce_html(string $stato, string $chiave, array $parametri): string
{
    $segni = ['ok' => '✓', 'adatta' => '!', 'blocco' => '✕'];
    return '<li class="' . e($stato) . '"><span class="segno" role="img" aria-label="' . e(t('rapporto.stato.' . $stato)) . '">'
        . ($segni[$stato] ?? '?') . '</span><span class="testo">' . e(t($chiave, $parametri)) . '</span></li>';
}

function voci_root_html(array $stato): string
{
    $voci = $stato['controllo']['voci'] ?? [];
    $html = '';
    foreach (is_array($voci) ? $voci : [] as $voce) {
        if (is_array($voce) && in_array($voce['stato'] ?? '', ['ok', 'adatta', 'blocco'], true) && is_string($voce['chiave'] ?? null)) {
            $html .= voce_html($voce['stato'], $voce['chiave'], is_array($voce['parametri'] ?? null) ? $voce['parametri'] : []);
        }
    }
    return $html;
}

function modulo(string $azione, string $contenuto, string $classe = 'modulo'): string
{
    return '<form method="post" class="' . e($classe) . '"><input type="hidden" name="modulo" value="' . e($_SESSION['modulo']) . '">'
        . '<input type="hidden" name="azione" value="' . e($azione) . '">' . $contenuto . '</form>';
}

function scheda(string $titolo, string $spiegazione, string $corpo): string
{
    return '<section class="scheda"><div class="intestazione"><div class="titoli"><h1>' . e($titolo) . '</h1>'
        . ($spiegazione !== '' ? '<p class="spiegazione">' . e($spiegazione) . '</p>' : '') . '</div></div>' . $corpo . '</section>';
}

function contenuto_pagina(array $impostazioni): string
{
    $html = '';
    if (!empty($_SESSION['errore'])) {
        $html .= '<p class="avviso blocco" role="alert">' . e(t($_SESSION['errore'])) . '</p>';
        unset($_SESSION['errore']);
    }

    if (empty($_SESSION['proprietario'])) {
        $_SESSION['file_prova'] ??= nuovo_file_prova();
        $corpo = '<div class="modulo"><p class="nota-piccola">' . e(t('cartella.proprieta.come')) . '</p>'
            . '<output class="codice-grande">' . e($_SESSION['file_prova']) . '</output>'
            . '<p class="nota-piccola">' . e(t('cartella.proprieta.dove', ['cartella' => realpath(__DIR__) ?: __DIR__])) . '</p></div>'
            . modulo('proprieta', '<div><button class="pulsante" type="submit">' . e(t('cartella.proprieta.fatto')) . '</button></div>');
        return $html . scheda(t('cartella.proprieta.titolo'), t('cartella.proprieta.perche'), $corpo);
    }

    if (empty($_SESSION['gettone'])) {
        $voci = controllo_php();
        $elenco = '';
        foreach ($voci as [$stato, $chiave, $parametri]) {
            $elenco .= voce_html($stato, $chiave, $parametri);
        }
        $html .= scheda(t('cartella.controllo.titolo'), t('cartella.controllo.spiegazione'), '<ul class="voci">' . $elenco . '</ul>');
        if (ha_blocchi($voci)) {
            return $html . '<p class="avviso blocco">' . e(t('cartella.controllo.bloccato')) . '</p>';
        }
        $avviso = '<ul class="elenco-avviso">';
        for ($i = 1; $i <= RIGHE_AVVISO; $i++) {
            $avviso .= '<li>' . e(t('consenso.avviso.' . $i)) . '</li>';
        }
        $avviso .= '</ul>';
        $campi = '<label class="casella"><input type="checkbox" name="accetto" value="1" required> <span>' . e(t('consenso.casella1')) . '</span></label>'
            . '<div><button class="pulsante" type="submit">' . e(t('consenso.prosegui')) . '</button></div>';
        return $html . scheda(t('consenso.avviso.titolo'), '', $avviso . modulo('conferma1', $campi));
    }

    $stato = stato_root();
    $fase = (string) ($stato['fase'] ?? 'attesa_comando');
    $voci_root = $stato ? voci_root_html($stato) : '';
    $esito_controllo = (string) ($stato['controllo']['esito'] ?? '');

    if ($fase === 'attesa_comando' || $fase === 'controllo' || ($fase === 'controllo_finito' && $esito_controllo === '')) {
        $comandi = comando_root($impostazioni);
        $corpo = '<div class="modulo"><p class="nota-piccola">' . e(t('cartella.comando.come')) . '</p>';
        $principale = $comandi['rete'] ?? $comandi['locale'];
        $corpo .= '<textarea class="riga" id="comando" readonly rows="4" spellcheck="false">' . e($principale) . '</textarea>'
            . '<div><button type="button" class="pulsante" data-copia="comando">' . e(t('riga.copia')) . '</button></div>';
        if (isset($comandi['rete'])) {
            $corpo .= '<details class="alternativa"><summary>' . e(t('cartella.comando.alternativa')) . '</summary>'
                . '<textarea class="riga" id="comando-locale" readonly rows="2" spellcheck="false">' . e($comandi['locale']) . '</textarea>'
                . '<div><button type="button" class="pulsante secondario" data-copia="comando-locale">' . e(t('riga.copia')) . '</button></div></details>';
        }
        $corpo .= '<p class="avviso attesa" id="in-attesa" aria-live="polite">' . e(t('cartella.comando.attesa')) . '</p></div>';
        return $html . scheda(t('cartella.comando.titolo'), t('cartella.comando.spiegazione'), $corpo)
            . ($voci_root !== '' ? scheda(t('rapporto.titolo'), '', '<ul class="voci">' . $voci_root . '</ul>') : '');
    }

    $rapporto = $voci_root !== '' ? scheda(t('rapporto.titolo'), '', '<ul class="voci">' . $voci_root . '</ul>') : '';

    if ($fase === 'attesa_conferma') {
        if (is_file(cartella_dati() . '/conferma.json')) {
            return $html . '<p class="avviso attesa" aria-live="polite">' . e(t('cartella.conferma.inviata')) . '</p>' . $rapporto;
        }
        $modifiche = '<ul class="elenco-avviso">';
        foreach ((array) ($stato['modifiche'] ?? []) as $voce) {
            if (is_string($voce) && preg_match('/^[a-z_]+$/', $voce)) {
                $modifiche .= '<li>' . e(t('consenso.modifica.' . $voce, ['dominio' => t('cartella.conferma.dominio_scelto')])) . '</li>';
            }
        }
        $modifiche .= '</ul>';
        $serve_dominio = (($stato['controllo']['dettagli']['server_web'] ?? '') === 'nginx');
        $parola = t('consenso.parola');
        $campi = '';
        if ($serve_dominio) {
            $campi .= '<label for="dominio">' . e(t('cartella.conferma.dominio')) . '</label>'
                . '<input class="campo normale" id="dominio" name="dominio" type="text" inputmode="url" autocomplete="off" spellcheck="false" maxlength="253" required'
                . ' placeholder="chat.example.com" value="' . e((string) ($_SESSION['dominio_inserito'] ?? '')) . '">'
                . '<p class="nota-piccola">' . e(t('cartella.conferma.dominio_nota', ['indirizzo' => (string) ($stato['controllo']['dettagli']['indirizzo'] ?? '')])) . '</p>';
        }
        $campi .= '<label class="casella"><input type="checkbox" name="backup" value="1" required> <span>' . e(t('consenso.casella2')) . '</span></label>'
            . '<label for="parola">' . e(t('consenso.chiedi_parola', ['parola' => $parola])) . '</label>'
            . '<input class="campo" id="parola" name="parola" type="text" autocomplete="off" spellcheck="false" maxlength="40" required>'
            . '<div><button class="pulsante" type="submit">' . e(t('cartella.conferma.installa')) . '</button></div>';
        return $html . $rapporto . scheda(t('consenso.modifiche.titolo'), '', $modifiche . modulo('conferma2', $campi));
    }

    if ($fase === 'pronta') {
        $indirizzo = (string) ($stato['indirizzo'] ?? '');
        $corpo = '<div class="modulo">';
        if (preg_match('#^https://[a-z0-9.-]+/benvenuto/$#', $indirizzo)) {
            $corpo .= '<p class="nota-piccola">' . e(t('cartella.pronta.spiegazione')) . '</p>'
                . '<div><a class="pulsante collegamento-pulsante" rel="noopener" href="' . e($indirizzo . '#codice=' . $_SESSION['gettone']) . '">' . e(t('procedura.apri')) . '</a></div>'
                . '<p class="nota-piccola">' . e(t('cartella.pronta.codice', ['codice' => strtoupper($_SESSION['gettone'])])) . '</p>';
        }
        $corpo .= '<p class="avviso leggera">' . e(t('cartella.pronta.rimozione')) . '</p></div>';
        return $html . scheda(t('avvio.pronta_titolo'), '', $corpo);
    }

    $messaggi = [
        'bloccato' => 'cartella.fine.bloccato',
        'annullata' => 'cartella.fine.annullata',
        'errore' => 'cartella.fine.errore',
        'errore_certificato' => 'procedura.fase.errore_certificato',
        'controllo_finito' => 'cartella.fase.lavoro',
        'certificato' => 'procedura.fase.certificato',
    ];
    $chiave = $messaggi[$fase] ?? 'cartella.fase.lavoro';
    $classe = in_array($fase, ['bloccato', 'annullata', 'errore', 'errore_certificato'], true) ? 'blocco' : 'attesa';
    $fine = $classe === 'blocco' ? modulo('ricomincia', '<div><button class="pulsante secondario" type="submit">' . e(t('cartella.ricomincia')) . '</button></div>', 'azioni') : '';
    return $html . '<p class="avviso ' . $classe . '" aria-live="polite">' . e(t($chiave, ['dettaglio' => (string) ($stato['dettaglio'] ?? '')])) . '</p>' . $rapporto . $fine;
}

/* ------------------------------------------------------------------ via */

header("Content-Security-Policy: default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'");
header('X-Content-Type-Options: nosniff');
header('Referrer-Policy: no-referrer');
header('X-Frame-Options: DENY');
header('Cache-Control: no-store');
header('X-Robots-Tag: noindex, nofollow');

avvia_sessione();
$lingue = elenco_lingue();
$lingua = scegli_lingua($lingue);

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
    gestisci_post($impostazioni);
}
if (($_GET['azione'] ?? '') === 'stato') {
    rispondi_json(stato_per_pagina());
}
$fase_iniziale = !empty($_SESSION['gettone']) ? (string) (stato_per_pagina()['fase']) : '';
?><!DOCTYPE html>
<html lang="<?= e($lingua) ?>">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <title><?= e(t('cartella.titolo')) ?> · Liberanos</title>
  <link rel="icon" href="favicon.ico" sizes="any">
  <link rel="stylesheet" href="liberanos.css">
  <script src="installa.js" defer></script>
</head>
<body data-fase="<?= e($fase_iniziale) ?>">
  <header class="testata">
    <span class="marchio"><img class="tessera" src="icona-liberanos.png" alt="" width="54" height="40"><span>Liberanos</span></span>
    <span class="sottotitolo"><?= e(t('cartella.titolo')) ?></span>
    <span class="spazio"></span>
    <nav class="lingue-cartella" aria-label="<?= e(t('comune.lingua')) ?>">
      <?php foreach ($lingue as $codice => $voce): ?>
        <a href="?lingua=<?= e($codice) ?>" class="<?= $codice === $lingua ? 'attiva' : '' ?>" hreflang="<?= e($codice) ?>"<?= $codice === $lingua ? ' aria-current="true"' : '' ?>><?= bandiera($voce['bandiera']) ?><span><?= e($voce['nome']) ?></span></a>
      <?php endforeach; ?>
    </nav>
  </header>
  <main class="contenuto">
    <?= contenuto_pagina($impostazioni) ?>
    <p class="avviso attesa" id="copiato" role="status" hidden><?= e(t('riga.copiata')) ?></p>
  </main>
  <footer class="piede">Liberanos © <a href="https://lomazzifederico.it" rel="noopener" target="_blank">Lomazzi Federico</a></footer>
</body>
</html>
