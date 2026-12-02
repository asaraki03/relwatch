# Продуктивність запитів до релізів

## Методика

- Дані: демо-seed плюс згенеровані релізи ([deploy/bench/generate.sql](../deploy/bench/generate.sql)), разом **200 292** рядки в `releases`.
- Середовище: PostgreSQL 17 у Docker (`docker compose`), ноутбук розробника, Windows.
- Запити: [deploy/bench/explain.sql](../deploy/bench/explain.sql), кожен через `EXPLAIN (ANALYZE, BUFFERS)`.
- «Глибока» сторінка: курсор на позиції 150 000-го релізу від найновішого.
- Повні плани: [bench/before.txt](bench/before.txt) (міграція 0001) і [bench/after.txt](bench/after.txt) (міграція 0002 з індексами).

Відтворити:

    docker compose exec api relwatch seed
    docker compose cp deploy/bench db:/tmp/bench
    docker compose exec db psql -U relwatch -d relwatch -f /tmp/bench/generate.sql
    docker compose exec db psql -U relwatch -d relwatch -f /tmp/bench/explain.sql

## Індекси (міграція 0002)

| Індекс | Для чого |
|---|---|
| `ix_releases_published_at_id (published_at, id)` | загальна стрічка: `ORDER BY published_at DESC, id DESC` і курсор |
| `ix_releases_repo_id_published_at_id (repo_id, published_at, id)` | стрічка одного репозиторію (`?repo_id=`) |

## Результати

| Запит | До, мс | Після, мс | Прискорення | План після |
|---|---:|---:|---:|---|
| Q1. Перша сторінка | 15.8 | 0.117 | ×135 | Index Scan Backward, читає 20 рядків |
| Q2a. Курсор через `OR` | 10.2 | 22.1 | гірше | індекс + Filter, відкидає ~150 000 рядків |
| Q2b. Курсор `(published_at, id) < (…)` | 8.9 | 0.104 | ×86 | Index Cond, одразу з потрібного місця |
| Q3. `OFFSET 150000` | 62.7 | 24.9 | ×2.5 | проходить 150 000 записів індексу |
| Q4. Один репозиторій | 2.7 | 0.212 | ×13 | Index Scan по `(repo_id, published_at, id)` |
| Q5. Стрічка непереглянутого | 43.6 | 0.123 | ×354 | Index Scan + Nested Loop по підписках |

## Висновки

1. **Без індексу** кожен запит стрічки читає всю таблицю (Seq Scan) і сортує її. Час росте разом з кількістю релізів.
2. **Індекс `(published_at, id)`** уже впорядкований так, як потрібно стрічці. PostgreSQL читає його з кінця і зупиняється після `LIMIT 20` рядків, тому час майже не залежить від розміру таблиці.
3. **Самого індексу мало: важлива форма умови курсора.** Умову `published_at < x OR (published_at = x AND id < y)` планувальник не може перетворити на межу індексу. Він іде індексом з початку й відкидає рядки фільтром, тому Q2a після індексу став навіть повільнішим. Порівняння рядків `(published_at, id) < (x, y)` має той самий зміст, але стає `Index Cond`, і пошук одразу починається з позиції курсора. Тому в `ReleaseRepository._page` використано `tuple_(...) < tuple_(...)`.
4. **OFFSET лишається O(n)**: навіть з індексом сервер мусить пройти всі пропущені рядки. Через це в API для релізів використано курсорну пагінацію (див. [ADR 0003](adr/0003-keyset-pagination.md)).
5. Абсолютні значення залежать від машини й кешу, тож важливі не мілісекунди, а порядок величини і вид плану.