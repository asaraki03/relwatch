-- Навантажувальні дані для замірів продуктивності: 200 000 релізів.
-- Запускати ПІСЛЯ relwatch seed (потрібні демо-репозиторії й користувачі).
-- Повторний запуск не дублює дані: github_id унікальний у межах репозиторію.
INSERT INTO releases (repo_id, github_id, tag, name, published_at, prerelease, html_url, body)
SELECT
    r.id,
    1000000 + g,
    'v' || (g / 100) || '.' || (g % 100) || '.0',
    'Bench release ' || g,
    timestamptz '2026-11-01' - (g * 7 + r.id) * interval '1 minute',
    g % 10 = 0,
    '',
    ''
FROM repos r
CROSS JOIN generate_series(1, 200000 / (SELECT count(*) FROM repos)) AS g
WHERE r.owner = 'relwatch-demo'
ON CONFLICT (repo_id, github_id) DO NOTHING;
-- Оновити статистику, щоб планувальник бачив реальний розмір таблиці.
ANALYZE releases;
SELECT count(*) AS releases FROM releases;