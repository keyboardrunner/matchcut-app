# Matchcut

Matchcut — веб-приложение для совместного выбора фильма. Оно помогает паре или компании друзей быстро договориться, что посмотреть, вместо бесконечного скроллинга каталогов и обсуждений.

## Статус проекта

Проект находится на стадии продуктового определения и подготовки к реализации MVP. Документы описывают целевое поведение и предварительные технические решения; наличие документации или staging-скрипта не означает, что приложение, production database или каталог уже развернуты.

## Документация

- [Дорожная карта проекта и статусы этапов (русский)](docs/ROADMAP.md)

- [Product Brief](docs/PRODUCT_BRIEF.md)
- [PRD](docs/PRD.md)
- [IA](docs/IA.md)
- [User Flows](docs/USER_FLOWS.md)
- [Tech Stack](docs/TECH_STACK.md)
- [Recommendation Engine](docs/RECOMMENDATION_ENGINE.md)
- [Movie DNA](docs/MOVIE_DNA.md)
- [User Preference Model](docs/USER_PREFERENCE_MODEL.md)
- [Movie Database Architecture](docs/MOVIE_DATABASE.md)
- [Data Sources & Access](docs/DATA_SOURCES.md)
- [Data Ingestion Pipeline](docs/DATA_INGESTION.md)
- [Movie DNA Generator](docs/MOVIE_DNA_GENERATOR.md)
- [Data Quality](docs/DATA_QUALITY.md)
- [Movie DNA JSON Schema](schemas/movie-dna.schema.json)
- [Data Pipeline README](data-pipeline/README.md)
- [Local movie data workflow](data/README.md)

## Принципы MVP

- Web App first.
- Guest-first: участие без обязательной регистрации.
- Без онбординга.
- Movie Night — центральная сущность.
- Matching — прозрачный и детерминированный; LLM не является обязательной зависимостью Recommendation Engine.
- Фокус на совместном решении, а не на создании ещё одного каталога фильмов.

## Data foundation

- TMDB — первый источник каталога и метаданных.
- IMDb, Letterboxd, Kinopoisk и Rotten Tomatoes — выбранные дополнительные источники рейтингов/отзывов, но их интеграции включаются только после подтверждения условий доступа, хранения и LLM-обработки.
- TMDB staging importer, JSONL validator, and explicit local catalog promotion command live in `data-pipeline/`.
- Generated staging and approved catalog files, as well as API credentials, are excluded from Git.
- Catalog data and Movie DNA are separate entities; provider ratings are not averaged.
- GitHub Actions validates each staging export and publishes the JSONL plus a machine-readable validation report as an expiring artifact. Manual review is required before local catalog promotion.

## Архитектура и инфраструктура

### Целевое направление

Matchcut проектируется как приложение с разделёнными слоями и независимо масштабируемыми компонентами. Не следует строить всю систему вокруг одного постоянно работающего VDS: пользовательский интерфейс, основная база данных и ресурсоёмкие фоновые вычисления имеют разные профили нагрузки.

Предварительная целевая схема для MVP:

- **Frontend / Web App:** Next.js + React + TypeScript, размещение на Vercel.
- **Backend и основная БД:** Supabase + PostgreSQL. PostgreSQL хранит каталог фильмов, Movie DNA, пользовательские предпочтения и события, а также данные Movie Night / групповых сессий.
- **Realtime:** Supabase Realtime для синхронизации состояния групповой сессии между участниками.
- **Auth:** Supabase Auth может использоваться для необязательных аккаунтов; MVP остаётся guest-first, регистрация не должна быть обязательной для участия.
- **Фоновые вычисления:** отдельные workers / jobs для импорта и обновления каталога, генерации и пересчёта Movie DNA, а также тяжёлых операций Recommendation Engine. На раннем этапе допустимы GitHub Actions и другие подходящие фоновые механизмы; постоянный worker добавляется по мере появления реальной потребности.
- **Внешние интеграции:** TMDB и другие источники данных подключаются через отдельный слой интеграций с учётом условий доступа и использования данных. AI API — отдельная опциональная зависимость, а не обязательная часть базового matching.

Это целевое архитектурное направление, а не заявление о том, что Vercel, Supabase или production-среда уже развернуты. Конкретные версии, тарифы, лимиты и детали конфигурации фиксируются в `docs/TECH_STACK.md` и уточняются при реализации.

### Принципы размещения и масштабирования

1. **Не привязывать продуктовую логику к хостингу.** Movie DNA Engine и Recommendation Engine должны быть самостоятельными модулями и не зависеть от Vercel, конкретного VDS или способа запуска.
2. **Отделять интерактивный запрос от тяжёлой работы.** Пользовательские API-запросы не должны синхронно выполнять массовый импорт, генерацию Movie DNA или большие пересчёты.
3. **Выносить фоновые задачи независимо.** Workers должны запускаться отдельно от frontend и масштабироваться по мере необходимости.
4. **Сохранять единый backend для клиентов.** Web App, будущий Telegram Mini App и возможный iOS WebView должны использовать общие API и модель данных, а не реализовывать собственную серверную логику.
5. **Масштабировать по узкому месту.** Не арендовать мощный VDS заранее: сначала измерять нагрузку и оптимизировать запросы, индексы, кэширование и фоновые процессы.
6. **Не смешивать каталог и Movie DNA.** Каталог хранит исходные и нормализованные сведения о фильмах; Movie DNA — отдельное вычисляемое представление, которое можно пересчитывать независимо.

### Роль VDS

VDS не является обязательной основой MVP. Его можно добавить как инфраструктуру для постоянно работающих Python/других workers, очередей задач или специализированных вычислений, если GitHub Actions и serverless/managed-механизмы перестанут подходить. Не следует без необходимости размещать на одном VDS frontend, PostgreSQL, очередь, workers и все пользовательские процессы: это связывает независимые компоненты и усложняет отказоустойчивость и масштабирование.

### Эволюция инфраструктуры

- **MVP:** managed hosting для frontend и managed PostgreSQL/backend; минимальная эксплуатационная нагрузка.
- **Movie DNA и ingestion:** вынести генерацию, импорт и пересчёты в фоновые jobs/workers.
- **Рост рекомендательной нагрузки:** добавить очередь, кэширование и оптимизацию БД; масштабировать вычислительные процессы отдельно.
- **Дальнейший рост:** при подтверждённой нагрузке выделять отдельные сервисы и серверные ресурсы, включая VDS или облачные workers.

## Быстрый старт

Инструкции по импорту, валидации и локальному продвижению каталога находятся в [data-pipeline/README.md](data-pipeline/README.md). Для реального запроса нужен TMDB API Read Access Token, который не включается в репозиторий.

## Решения и предположения

Документы отделяют подтверждённые решения от гипотез. Если исследование или реализация опровергает гипотезу, обновляйте соответствующие документы. Не считайте неподтверждённые параметры окончательными.

## Data pipeline

See [`docs/DATA_INGESTION.md`](docs/DATA_INGESTION.md) for the ingestion workflow and [`docs/CATALOG_SAMPLING.md`](docs/CATALOG_SAMPLING.md) for the catalog sampling strategy.

