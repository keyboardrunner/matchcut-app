# Movie Database Pipeline

## Назначение

Единый GitHub Actions workflow `.github/workflows/movie-database-pipeline.yml` объединяет пополнение staging-каталога, обогащение MDBList, сбор Kinopoisk search candidates, импорт подготовленных данных в Supabase и read-only аудит.

Workflow имеет два режима. Это один экшен и один интерфейс запуска, но staging и production apply разделены намеренно: production-пакет сначала должен быть сформирован и проверен, и только после этого пользователь запускает apply.

## Режимы запуска

### 1. `stage`

Параметры:

- `batch_size`: 50, 100, 300 или 500 новых фильмов;
- `resume_run_id`: необязательный ID предыдущего успешного staging-запуска этого же workflow;
- `confirm_kinopoisk_candidate_export`: явное подтверждение поиска минимальных идентификаторов/названий/годов через Kinopoisk API.

Что происходит:

1. Восстанавливаются TMDB, MDBList и Kinopoisk checkpoints и quota ledgers из предыдущего pipeline artifact, если указан `resume_run_id`.
2. TMDB importer получает целевой общий размер каталога `текущее число уникальных TMDB ID + batch_size`. Существующие ID не импортируются повторно.
3. Нормализованный каталог проходит валидацию. Отдельно формируется `new_movies.jsonl` — только фильмы, добавленные в текущем запуске.
4. MDBList обогащает новые ещё не обработанные фильмы. Вызовы автоматически делятся на допустимые порции до 400 за invocation; checkpoint и дневной ledger сохраняются.
5. Kinopoisk собирает search candidates. Вызовы делятся на порции до 100 за invocation; общий дневной лимит и spacing контролируются существующим quota-aware fetcher.
6. Cross-source matching строит offline-кандидаты соответствий и отчёт покрытия. Кандидаты остаются неподтверждёнными.
7. Полный пакет данных, checkpoints, ledgers и отчёты загружаются в artifact `matchcut-movie-database-pipeline-<run_id>`.

Если квота MDBList или Kinopoisk исчерпана, pipeline сохраняет checkpoint и показывает `quota_deferred`. Следующий staging-запуск можно продолжить через `resume_run_id`. Не нужно запускать старые отдельные enrichment workflows.

### 2. `apply`

Параметры:

- `source_run_id`: ID успешного staging-запуска;
- `confirm_reviewed=true`: подтверждение проверки staging artifact и отчётов;
- `confirm_production_write=true`: отдельное явное разрешение на запись в production Supabase.

Что происходит:

1. Проверяется, что исходный staging run завершился успешно.
2. Загружается его artifact.
3. Только новые TMDB фильмы из `new_movies.jsonl` импортируются через транзакционный `import_tmdb_catalog_batch`.
4. Только новые MDBList observations из `delta-checkpoint.json` импортируются через `import_mdblist_rating_batch`.
5. Запускается read-only `matchcut-supabase-audit`.
6. Отчёты импорта и аудита публикуются в отдельном artifact.

Повторный apply того же staging artifact не должен дублировать фильмы, внешние ID и rating snapshots: для импортируемых данных используются существующие idempotency keys. При этом каждая новая попытка импорта может создавать отдельные строки в журнале import jobs.

## Важные ограничения и безопасность

- **Production не изменяется в режиме `stage`.** Только `apply` с двумя подтверждениями может писать в Supabase.
- TMDB и MDBList импортируются автоматически в рамках apply. MDBList сохраняет upstream provider attribution, исходную шкалу и provenance.
- **Kinopoisk search candidate не равен подтверждённому соответствию.** Даже точное совпадение названия/года остаётся кандидатом до ручной проверки. Текущий workflow формирует crosswalk review artifact, но не записывает неподтверждённые Kinopoisk ID в `movie_external_ids`. Отдельный процесс утверждения и импорта verified crosswalk должен быть завершён до включения автоматической записи Kinopoisk IDs.
- Workflow не собирает тексты отзывов, авторов отзывов и не генерирует Movie DNA.
- Действующие квоты не увеличиваются: MDBList — до 900 запросов в сутки и 400 за invocation; Kinopoisk — до 450 запросов в сутки и 100 за invocation. Для больших batch workflow делает несколько invocation и корректно останавливается на дневном лимите.
- Artifact содержит cumulative checkpoints для возобновления и хранится 30 дней. Для долгосрочного хранения состояния впоследствии следует перейти на постоянное object storage/таблицу ingestion state.
- Секреты API и Supabase используются только в GitHub Actions и не записываются в artifacts или логи.

## Рекомендуемый сценарий

1. Запустить `stage` с размером 50 для первого smoke batch; после успешной проверки увеличить размер до 100/300/500.
2. Просмотреть TMDB validation, MDBList enrichment и Kinopoisk crosswalk reports.
3. Запустить `apply` с ID staging run и обеими production confirmations.
4. Проверить Supabase audit report.
5. Для следующей порции запустить `stage` и указать последний успешный staging run как `resume_run_id`.

После исчерпания дневной квоты следующий запуск с тем же checkpoint продолжает незавершённые provider lookups, а не повторяет успешно завершённые.
