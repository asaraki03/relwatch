GitHub REST API: нотатки про джерело даних
Дата перевірки: 01.12.2026.

Ендпоінт
GET https://api.github.com/repos/{owner}/{repo}/releases

Пагінація
per_page: за замовчуванням 30, максимум 100.
page: номер сторінки, за замовчуванням 1.
Поля релізу, що використовуємо
id, tag_name, name, published_at, prerelease, draft, html_url, body.

Особливості
Чернетки (draft) бачать лише користувачі з правом push, тож для публічних даних вони не очікуються.
Звичайні git-теги без релізу в список не потрапляють.
Ліміти запитів (primary rate limit)
Без токена: 60 запитів на годину з однієї IP-адреси.
З персональним токеном: 5000 запитів на годину.
Заголовки відповіді: x-ratelimit-limit, x-ratelimit-remaining, x-ratelimit-used, x-ratelimit-reset (час скидання в epoch-секундах UTC).
Перевищення ліміту дає статус 403 або 429.
Secondary rate limits
Для більшості GET-запитів 1 бал; не більше 900 балів на хвилину на ендпоінт; не більше 100 одночасних запитів.
Якщо є заголовок retry-after, чекати вказану кількість секунд. Якщо x-ratelimit-remaining дорівнює 0, чекати до x-ratelimit-reset. Інакше чекати щонайменше хвилину, далі збільшувати паузу експоненційно й обмежити кількість спроб.
Джерела
https://docs.github.com/en/rest/releases/releases
https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api