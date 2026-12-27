<?php
declare(strict_types=1);

function h(string $s): string
{
    return htmlspecialchars($s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

$host = isset($_SERVER['HTTP_HOST']) ? (string) $_SERVER['HTTP_HOST'] : 'unknown';
$config = [];
$configFile = __DIR__ . '/site-config.json';
if (is_readable($configFile)) {
    $decoded = json_decode((string) file_get_contents($configFile), true);
    if (is_array($decoded)) {
        $config = $decoded;
    }
}
$domains = [];
if (isset($config['domains']) && is_array($config['domains'])) {
    foreach ($config['domains'] as $entry) {
        if (is_string($entry) && $entry !== '') {
            $domains[] = $entry;
        }
    }
}

$showDb = isset($_GET['read']) && $_GET['read'] === 'demo';
$rows = null;
$dbError = null;
if ($showDb) {
    try {
        // Every database setting is REQUIRED from the container environment
        // (compose sets all five); a missing one is refused, never defaulted.
        $env = static function (string $name): string {
            $value = getenv($name);
            if ($value === false || $value === '') {
                throw new RuntimeException('database configuration is unavailable');
            }
            return $value;
        };
        $pw = @file_get_contents($env('DB_PASSWORD_FILE'));
        if ($pw === false) {
            throw new RuntimeException('database credential is unavailable');
        }
        $dsn = sprintf(
            'mysql:host=%s;port=%s;dbname=%s;charset=utf8mb4',
            $env('DB_HOST'),
            $env('DB_PORT'),
            $env('DB_NAME')
        );
        $pdo = new PDO($dsn, $env('DB_USER'), trim($pw), [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_TIMEOUT => 3,
        ]);
        $rows = $pdo->query('SELECT id, name FROM demo_items ORDER BY id')->fetchAll(PDO::FETCH_ASSOC);
    } catch (Throwable $e) {
        $dbError = 'The demo database could not be read right now.';
    }
}
?>
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><?= h($host) ?> -- apache-mariadb demo stack</title>
<style>
body { font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 46rem; line-height: 1.5; padding: 0 1rem; }
code, .host { font-family: ui-monospace, monospace; }
.host { font-size: 1.4rem; font-weight: 600; }
table { border-collapse: collapse; margin-top: 1rem; }
th, td { border: 1px solid #999; padding: .35rem .7rem; text-align: left; }
.button { display: inline-block; margin-top: 1rem; padding: .5rem 1rem; border: 1px solid #333; border-radius: 4px; text-decoration: none; color: inherit; }
.note { color: #444; font-size: .9rem; }
</style>
</head>
<body>
<h1>apache-mariadb demo stack</h1>
<p>You are viewing this stack through the host <span class="host"><?= h($host) ?></span>.</p>
<p>This stack serves a hardened Apache httpd + PHP-FPM front end with a private MariaDB database.</p>
<h2>Configured domains</h2>
<ul>
<?php if ($domains === []): ?>
<li>(the stack's default host only)</li>
<?php else: ?>
<?php foreach ($domains as $domain): ?>
<li><code><?= h($domain) ?></code></li>
<?php endforeach; ?>
<?php endif; ?>
</ul>
<h2>Demo database</h2>
<p>The demo table was seeded with the stack's application database user.</p>
<p><a class="button" href="?read=demo">Read demo rows</a></p>
<?php if ($showDb): ?>
<?php if ($dbError !== null): ?>
<p><?= h($dbError) ?></p>
<?php elseif ($rows !== null): ?>
<table>
<thead><tr><th>id</th><th>name</th></tr></thead>
<tbody>
<?php foreach ($rows as $row): ?>
<tr><td><?= h((string) ($row['id'] ?? '')) ?></td><td><?= h((string) ($row['name'] ?? '')) ?></td></tr>
<?php endforeach; ?>
</tbody>
</table>
<?php endif; ?>
<?php endif; ?>
<p class="note">This is the stack's demo page. Replace the contents of the webroot with your own site to go live.</p>
</body>
</html>
