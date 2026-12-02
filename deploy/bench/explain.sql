-- Плани виконання головних запитів релізів. Запускати до й після міграції з індексами.
-- EXPLAIN (ANALYZE, BUFFERS) показує реальний час і кількість прочитаних сторінок.

-- Курсор «глибокої» сторінки: позиція 150 000-го релізу від найновішого.
SELECT published_at AS cur_ts, id AS cur_id
FROM releases ORDER BY published_at DESC, id DESC OFFSET 150000 LIMIT 1 \gset

\echo '=== Q1. Перша сторінка релізів'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM releases
ORDER BY published_at DESC, id DESC
LIMIT 20;

\echo '=== Q2a. Глибока сторінка за курсором, умова через OR (стара версія _page)'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM releases
WHERE published_at < :'cur_ts' OR (published_at = :'cur_ts' AND id < :cur_id)
ORDER BY published_at DESC, id DESC
LIMIT 20;

\echo '=== Q2b. Глибока сторінка за курсором, порівняння рядків (нова версія _page)'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM releases
WHERE (published_at, id) < (:'cur_ts', :cur_id)
ORDER BY published_at DESC, id DESC
LIMIT 20;

\echo '=== Q3. Глибока сторінка, OFFSET (для порівняння з курсором)'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM releases
ORDER BY published_at DESC, id DESC
OFFSET 150000 LIMIT 20;

\echo '=== Q4. Релізи одного репозиторію'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM releases
WHERE repo_id = (SELECT min(id) FROM repos)
ORDER BY published_at DESC, id DESC
LIMIT 20;

\echo '=== Q5. Стрічка непереглянутого для user1'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT r.* FROM releases r
JOIN subscriptions s ON s.repo_id = r.repo_id
    AND s.user_id = (SELECT id FROM users WHERE email = 'user1@relwatch.local')
WHERE NOT EXISTS (
    SELECT 1 FROM release_views v WHERE v.user_id = s.user_id AND v.release_id = r.id
)
ORDER BY r.published_at DESC, r.id DESC
LIMIT 20;