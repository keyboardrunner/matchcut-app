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
5. Kinopoisk ищет кандидатов по оригинальному названию вместе с годом выпуска, затем отбирает только точные нормализованные совпадения названий и получает detail records для ограниченного shortlist. Search и detail-запросы учитываются одним quota ledger: не более 450 запросов/сутки, 100 за invocation, spacing 2,2 секунды. Checkpoint отдельно хранит завершённые поиски и полученные detail records.
6. Cross-source matching строит evidence-based crosswalk и отчёт покрытия. High-confidence candidate формируется только для уникальной пары с точным IMDb ID, точным названием, совпадающим годом, типом FILM и без конфликта длительности; это предложение для ручного подтверждения, а не verified mapping.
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
- **Kinopoisk search candidate не равен подтверждённому соответствию.** Поиск использует название + год как контекст, но эти данные не доказывают идентичность. Для high-confidence review требуется detail record и уникальный точный IMDb ID, согласованный с TMDB, плюс точное нормализованное название, совпадающий год, тип FILM и отсутствие существенного runtime-конфликта. Такой результат всё равно ожидает ручного подтверждения. Совпадение только по названию/году/длительности никогда не дают high-confidence статус. Неоднозначные, неполные и конфликтующие пары остаются на ручной проверке или отклоняются. Даже high-confidence staging candidates не записываются в production: отдельный review/apply процесс для movie_external_ids обязателен.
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

## Строгая верификация TMDB ↔ Kinopoisk

### Поиск и получение доказательств

- Каждый поисковый запрос формируется из оригинального названия TMDB и года релиза; поиск по одному короткому названию не считается достаточным.
- Search response используется только для discovery. Из него сохраняются минимальные идентификаторы и названия.
- Detail endpoint Kinopoisk вызывается только для кандидатов с точным нормализованным совпадением хотя бы одного названия TMDB. На один TMDB-фильм проверяются максимум три таких кандидата; превышение лимита явно маркируется как неполная проверка, а не как отсутствие совпадений.
- Search и detail requests используют один общий quota ledger и один per-run budget. Лимиты не повышаются: 450 запросов/сутки, 100 за invocation, пауза 2,2 секунды. Checkpoint позволяет продолжить с незавершённых detail lookups без повторения успешного поиска.

### Уровни решения

| Уровень | Условия | Результат |
|---|---|---|
| High-confidence review | Уникальный точный IMDb ID в обеих базах; точное нормализованное название; совпадающий год; Kinopoisk type = FILM (если указан); нет runtime-конфликта свыше 2 минут | Сильный кандидат, ожидающий ручного подтверждения |
| Manual review | Совпали название и год, но нет уникального IMDb ID; либо не хватает части метаданных | Не verified; требуется проверка |
| Rejected | Конфликт года, существенный конфликт длительности, тип не полнометражный фильм, конфликт one-to-one или иное противоречие | Связь запрещена |
| Detail required | Есть только search candidate, detail record не получен | Нельзя связывать |

Ключевая гарантия: production verified crosswalk содержит только пары, прошедшие ручное подтверждение и глобальную проверку уникальности. Система оптимизирует precision, а не coverage. 100% покрытие всех фильмов не обещается: часть записей может остаться unmapped, пока не появятся достаточные независимые идентификаторы или ручное подтверждение.

### Граница production

High-confidence означает, что staging matcher прошёл строгие формальные проверки идентичности. Это всё ещё не verified mapping: окончательное подтверждение человеком обязательно. В текущем unified pipeline Kinopoisk IDs не импортируются в Supabase. Для production потребуется отдельный reviewable mapping artifact, проверка глобальной уникальности TMDB ID и Kinopoisk ID, отдельное подтверждение пользователя и идемпотентный importer.