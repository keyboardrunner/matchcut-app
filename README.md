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

## Быстрый старт

Инструкции по импорту, валидации и локальному продвижению каталога находятся в [data-pipeline/README.md](data-pipeline/README.md). Для реального запроса нужен TMDB API Read Access Token, который не включается в репозиторий.

## Решения и предположения

Документы отделяют подтверждённые решения от гипотез. Если исследование или реализация опровергает гипотезу, обновляйте соответствующие документы. Не считайте неподтверждённые параметры окончательными.

## Data pipeline

See [`docs/DATA_INGESTION.md`](docs/DATA_INGESTION.md) for the ingestion workflow and [`docs/CATALOG_SAMPLING.md`](docs/CATALOG_SAMPLING.md) for the catalog sampling strategy.

