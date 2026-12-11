# Tech Stack & Technical Architecture

## 1. Цель

Документ фиксирует предлагаемую техническую основу Matchcut MVP. Это архитектурное предложение, а не утверждение, что технологии уже выбраны, подключены или развернуты.

Ключевые требования: быстрый запуск Web App, гостевой доступ, синхронизация Movie Night, безопасное серверное управление состоянием и возможность позднее добавить другие оболочки.

## 2. Предлагаемый стек

| Область | Предложение | Причина |
|---|---|---|
| Web framework | Next.js App Router | React-приложение с серверными возможностями |
| Язык | TypeScript | Типизация доменных моделей и API |
| UI | React | Компонентный интерфейс |
| Стили | Tailwind CSS | Быстрая итерация интерфейса |
| Backend / DB | Supabase + PostgreSQL | База данных, серверные функции и realtime-возможности |
| Hosting | Vercel | Простой деплой Next.js |
| Version control | GitHub | Код, документация и история изменений |
| Movie metadata | TMDB как кандидат | Метаданные и изображения фильмов; условия использования проверить до релиза |

Окончательный выбор нужно подтвердить при создании проекта и проверить на актуальность тарифов, ограничений и условий использования.

## 3. Архитектурный стиль

Для MVP предлагается **модульный монолит**, а не микросервисы.

Причины:
- небольшая команда и ограниченный объём продукта;
- проще локальная разработка и деплой;
- доменные границы можно поддерживать внутри одного приложения;
- при необходимости отдельные модули можно выделить позже.

Бизнес-логика не должна быть тесно связана с React-компонентами или конкретным провайдером базы данных.

## 4. Предлагаемые модули

- **movie-nights** — создание сессий и управление жизненным циклом;
- **participants** — присоединение, гостевая идентичность и права;
- **preferences** — сбор Current Vibe, хранение Taste DNA и Session Model;
- **preference-history** — append-only журнал пользовательских событий и построение User History;
- **external-profile-imports** — подключение внешних пользовательских профилей и раздельная синхронизация оценок/watchlist; интеграции не должны напрямую менять Taste DNA в обход Raw Events/User History;
- **recommendation-engine** — Candidate Retrieval, Individual Utility, NSW и diversity reranking;
- **session-learning** — анализ Yes/No и обновление Session Model;
- **matching** — генерация кандидатов, оценка и ранжирование;
- **movies** — нормализованная модель фильма и адаптер источника метаданных;
- **decisions** — реакции, голосование или другой выбранный механизм фиксации результата;
- **realtime** — доставка изменений состояния клиентам.

## 5. Предлагаемая структура проекта

Структура уточняется после инициализации Next.js-приложения. Возможный вариант:

- src/app/
- src/components/
- src/features/movie-nights/
- src/features/participants/
- src/features/preferences/
- src/features/matching/
- src/features/movies/
- src/features/decisions/
- src/lib/supabase/
- src/lib/validation/
- src/server/services/
- src/server/repositories/
- src/domain/movie-night/
- src/domain/participant/
- src/domain/matching/
- docs/

Не создавать абстракции заранее без реальной потребности. Структура должна помогать изолировать доменную логику, а не увеличивать количество файлов ради архитектурной чистоты.

## 6. Модель данных (черновик)

### movie_nights
- id
- status
- host_participant_id
- invite_code_hash или другой безопасный механизм приглашения
- created_at
- updated_at
- completed_at

### participants
- id
- movie_night_id
- display_name
- role
- credential_hash
- joined_at
- last_seen_at

### preferences
- id
- participant_id
- payload или нормализованные поля
- updated_at

### Movie catalog
The canonical catalog and its supporting tables are defined in [MOVIE_DATABASE.md](./MOVIE_DATABASE.md) and the initial Supabase migration at supabase/migrations/20261208000000_movie_catalog.sql:
- movies — canonical film record; provider IDs are not the primary key;
- movie_external_ids — provider-to-canonical identity mapping;
- movie_ratings — provider-specific ratings and vote counts, never averaged;
- movie_source_evidence — provenance and permission-aware evidence references;
- movie_dna — current Content DNA and Audience DNA profile;
- movie_dna_versions — append-only profile history;
- movie_import_jobs — ingestion observability and checkpoints.

TMDB is the first enabled catalog adapter. Other selected providers remain disabled until their terms and data-processing permissions are confirmed.

### recommendations
- id
- movie_night_id
- movie_id
- score
- explanation
- rank

### decisions
- id
- movie_night_id
- movie_id
- decision_payload
- created_at

### interaction_events
- id / event_id (unique)
- event_type
- actor_id
- user_id (nullable for guests)
- movie_night_id
- movie_id (nullable)
- recommendation_batch_id (nullable)
- payload
- occurred_at
- created_at

### user_preference_snapshots
- id
- user_id
- model_version
- profile
- confidence
- evidence_summary
- computed_at

### session_preference_snapshots
- id
- movie_night_id
- model_version
- profile
- confidence
- computed_at

### recommendation_batches
- id
- movie_night_id
- algorithm_version
- input_snapshot
- created_at

Схема предварительная. Нормализацию и индексы следует определить на основе выбранной механики выбора и фактических запросов.

## 7. Гостевая идентичность и безопасность

- Участие в MVP не требует постоянного аккаунта.
- Credential участника должен быть криптографически стойким и генерироваться сервером.
- Credential не должен передаваться в URL.
- В базе хранится хеш credential, а не открытое значение.
- По возможности использовать защищённые HttpOnly cookies с подходящими SameSite и Secure атрибутами.
- Все изменяющие операции проверяются сервером.
- RLS и серверная авторизация должны быть согласованы: не полагаться на клиентские проверки.
- Invite token и participant credential — разные сущности с разными полномочиями.
- Предусмотреть rate limiting, срок жизни сессий/приглашений и безопасную обработку повторных запросов.

Конкретная модель угроз и реализация политик доступа должны быть проверены до публичного запуска.

## 8. Realtime и состояние

Realtime нужен для:
- появления и выхода участников;
- обновления статусов предпочтений;
- изменения этапа Movie Night;
- обновления результатов выбора.

События realtime не являются источником истины. Источник истины — серверное состояние в базе. После переподключения клиент должен иметь возможность заново получить актуальный snapshot.

## 9. Matching engine

Начальная версия — детерминированный алгоритм с отдельными модулями Candidate Retrieval, Individual Utility, NSW, diversity reranking и Session Learning.

- Yes/No сохраняются как исходные события; No не является hard exclusion и не обнуляет Utility.
- Session Model обновляется по агрегированным реакциям в пределах Movie Night.
- Авторизованная User History сохраняется между сессиями; Taste DNA постепенно пересчитывается по повторяющимся сигналам.
- Session Learning не изменяет Taste DNA напрямую.
- LLM, embeddings и vector search не являются обязательными зависимостями MVP.

Полный математический и поведенческий контракт описан в [RECOMMENDATION_ENGINE.md](RECOMMENDATION_ENGINE.md), структура фильма — в [MOVIE_DNA.md](MOVIE_DNA.md), накопительная персонализация — в [USER_PREFERENCE_MODEL.md](USER_PREFERENCE_MODEL.md).

## 10. Источник данных о фильмах

TMDB рассматривается как кандидат для метаданных. До публичного использования необходимо проверить:
- условия API и атрибуции;
- коммерческие ограничения и требования к отображению;
- доступность данных по регионам;
- ограничения по частоте запросов;
- правила кэширования и хранения изображений.

Данные о том, где смотреть фильм, могут зависеть от региона и источника. Нельзя обещать эту функцию без подтверждённого провайдера и проверки покрытия.

Интеграции Letterboxd, Кинопоиск, IMDb и пользовательских watchlist не входят в базовый MVP. Будущие интеграции профилей Кинопоиска, Letterboxd и IMDb и общая семантика импортируемых оценок/watchlist описаны в [EXTERNAL_PROFILE_IMPORTS.md](EXTERNAL_PROFILE_IMPORTS.md).

## 11. Платформенная стратегия

- Этап 1: адаптивный Web App.
- Возможный этап 2: Telegram Mini App.
- Возможный этап 3: iOS WebView или отдельное приложение, если это будет оправдано.

Доменная логика и серверный API должны оставаться независимыми от конкретной оболочки. Не добавлять Telegram/iOS SDK в MVP до появления реального требования.

## 12. Инженерные принципы

- TypeScript strict mode.
- Валидация входных данных на сервере.
- Доменная логика отдельно от UI.
- Явные состояния и допустимые переходы Movie Night.
- Минимальные права доступа.
- Никаких секретов в клиентском коде и репозитории.
- Тесты для переходов состояний, прав участников и matching.
- Логирование без credentials и чувствительных токенов.
- Не добавлять зависимости без понятной пользы.

## 13. Этапы реализации

1. Инициализировать приложение и базовую инфраструктуру.
2. Создать модель Movie Night и серверные операции.
3. Реализовать гостевое присоединение.
4. Добавить Lobby и realtime-синхронизацию.
5. Добавить Preferences.
6. Подключить источник метаданных фильмов.
7. Реализовать и протестировать matching.
8. Реализовать выбранную механику Decision.
9. Провести тестирование основного сценария и подготовить деплой.

## 14. Технические решения, требующие подтверждения

- окончательный стек и версии;
- модель гостевого credential и восстановления сессии;
- срок жизни Movie Night;
- правила доступа и RLS;
- схема данных после выбора механики голосования;
- источник метаданных и условия его использования;
- hosting и deployment pipeline.
