# Домашнее задание № 2 — LLM Ask Proxy

Микросервис на Python/FastAPI принимает POST /ask на порту 5555 и обращается к облачной LLM через OpenAI-совместимый Chat Completions API. Провайдер по умолчанию — Groq, как в курсовом проекте. Скачивать или запускать модель не требуется.

## Результат проверки

**34 автоматических теста пройдены**, Docker-образ собран и проверен. Реальный запрос через контейнер к Groq (`openai/gpt-oss-20b`) вернул **HTTP 200**. [Отчёт с фактическим запросом и ответом](REPORT.md); [данные реального запуска без API-ключа](verification/live-check.json).

## Сдача

Решение находится в ветке **lesson-02 вашего форка** учебного репозитория. Отдельный репозиторий не нужен. Dockerfile, .dockerignore, .github/workflows/check-lesson-02.yml и .devcontainer находятся в корне форка; код, тесты и настройки — в lesson-02/solution. Для сдачи отправьте ссылку на ветку вида https://github.com/alt1tla/mpu_nlp_autumn_2026/tree/lesson-02. Изменения нужно закоммитить и отправить в свой origin; pull request в репозиторий преподавателя для сдачи ссылки не требуется.

## Настройки и Docker

В папке lesson-02/solution скопируйте .env.example в .env и заполните API_KEY действующим ключом Groq:

~~~dotenv
API_KEY=ваш_ключ_Groq
BASE_URL=https://api.groq.com/openai/v1
MODEL=openai/gpt-oss-20b
~~~

Ключ можно создать в https://console.groq.com/keys; подходит действующий ключ аккаунта из курсового проекта. Секреты не встроены в код. Файл .env исключён из Git и Docker-контекста. MODEL можно заменить доступным аккаунту идентификатором без изменения кода.

Сборка выполняется из корня форка на ветке lesson-02. Для запуска перейдите к файлу .env:

~~~bash
docker build -t llm-ask .
cd lesson-02/solution
docker run --rm --name llm-ask -p 5555:5555 --env-file .env llm-ask
~~~

Проверка из другого терминала:

~~~bash
curl --fail-with-body -X POST http://localhost:5555/ask \
  -H 'Content-Type: application/json' \
  -d '{"query":"Почему трава зелёная? Ответь кратко."}'
~~~

Ответ: HTTP 200 и JSON с единственным полем answer, содержащим реальный ответ модели. Точный текст заранее неизвестен. В Windows PowerShell используйте curl.exe вместо curl либо откройте http://localhost:5555/docs и отправьте запрос через интерактивную документацию.

## Вариант без установок на компьютере — GitHub Codespaces

1. Отправьте ветку lesson-02 в свой форк на GitHub.
2. Выберите ветку lesson-02 и откройте Code → Codespaces → Create codespace on lesson-02. Конфигурация .devcontainer подготовит Python и Docker внутри облачной среды.
3. В **терминале Codespace**, находясь в корне репозитория, создайте lesson-02/solution/.env. Ввод ключа скрыт; ключ не попадает в команду или её историю:

~~~bash
read -rsp 'Groq API key: ' GROQ_KEY; echo
(umask 077; printf 'API_KEY=%s\nBASE_URL=https://api.groq.com/openai/v1\nMODEL=openai/gpt-oss-20b\n' "$GROQ_KEY" > lesson-02/solution/.env)
unset GROQ_KEY
~~~

4. Выполните команды сборки и запуска из предыдущего раздела. В другом терминале выполните curl для проверки.

В панели Ports доступен порт 5555; оставьте его видимость Private. Открыв его адрес с /docs, можно отправить запрос из браузера. localhost здесь означает облачную машину Codespace. При остановке Codespace сервис недоступен. Постоянный хостинг для сдачи исходников не требуется; использование Codespaces учитывается в квотах аккаунта GitHub.

## GitHub Actions

В форке GitHub может потребовать включить Actions: откройте вкладку Actions и подтвердите запуск workflow в своём форке.

При push и pull request workflow Check LLM proxy запускает тесты, собирает Docker-образ и проверяет контейнер с отдельным **тестовым** OpenAI-совместимым сервером. Это не реальный запрос к Groq. Рабочий сервис не подменяет ответы при ошибках провайдера.

Для одного реального запроса полностью в облаке:

1. Settings → Secrets and variables → Actions → New repository secret.
2. Создайте secret GROQ_API_KEY со значением вашего ключа.
3. Actions → Check LLM proxy → Run workflow → включите live.
4. Job live соберёт контейнер, отправит реальный POST /ask и выведет ответ. После проверки контейнер удаляется. Ключ в журнал не выводится.

Это проверка, а не постоянное развёртывание сервиса. Обычные тесты не требуют ключа.

## API

Запрос: POST /ask, Content-Type: application/json, тело {"query":"текст запроса"}.

Успех: HTTP 200, тело {"answer":"текст ответа модели"}.

| Код | Причина |
| --- | --- |
| 422 | Нет query, значение не строка, пустой текст, больше 20 000 символов, лишние поля или неверный JSON |
| 429 | Лимит провайдера; при наличии передаётся числовой Retry-After |
| 502 | Провайдер недоступен, отклонил запрос либо вернул некорректный/пустой ответ |
| 504 | Таймаут обращения к модели |

При отсутствии API_KEY, BASE_URL или MODEL приложение откажется запускаться. GET /health проверяет сервис без обращения к модели. GET /docs — интерактивная документация. История не хранится: каждый query передаётся отдельным user-сообщением. Автоматические повторы не выполняются. Тела ошибок провайдера пользователю не передаются.

Реализация использует асинхронный httpx для прямого запроса к OpenAI-совместимому /chat/completions. Процесс в контейнере работает от непривилегированного пользователя.

## Тесты

~~~bash
cd lesson-02/solution
python -m pip install -r requirements-dev.txt
python -m pytest -q
~~~

Проверяются передача русского текста, модель, URL и авторизация, валидация query, ошибки сети, таймауты, лимиты провайдера, обработка повреждённого ответа, отсутствие ключа в ошибках и настройки окружения.

## Документация

- [Groq: OpenAI compatibility](https://console.groq.com/docs/openai)
- [Groq: модели](https://console.groq.com/docs/models)
- [GitHub: порты Codespaces](https://docs.github.com/en/codespaces/developing-in-a-codespace/forwarding-ports-in-your-codespace)
