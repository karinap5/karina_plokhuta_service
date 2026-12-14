# ДЗ 3 — Плохута Карина, БИСТ-24-ПО-3, вариант 3
Папка открывается в VS Code. Все команды — в терминале VS Code, из папки DZ3.
Docker Desktop запусти вручную и дождись Engine running. Перед нагрузкой останови свои другие учебные контейнеры, если они работают. Не удаляй их.
Логин и пароль сайта: demo / demo. Сайт http://localhost:20813.
Сохраняй скриншоты под указанными названиями. Если команда выдаёт ошибку, не продолжай вслепую.

## Быстрые команды — как в ЛР 9

Один раз в терминале VS Code:
```zsh
source ./shot03.zsh
```
После этого вводи по порядку, по одной команде на скриншот:

| Команда | Что показать | Прежнее обозначение в отчёте |
|---|---|---|
| `shot 1 1` | Запуск и наполнение | shot 1 1 |
| `shot 2 2` | Тесты исходной версии | shot 1 2 |
| `shot 3 3` | SQL-журнал | shot 2 1 |
| `shot 4 4` | Исходный план | shot 2 2 |
| `shot 5 5` | Индексы и новый план | shot 2 3 |
| `shot 6 6` | Замер после индексов | shot 2 4 |
| `shot 7 7` | Без кеша | shot 3 1 |
| `shot 8 8` | С кешем | shot 3 2 |
| `shot 9 9` | Интерфейс кеша | shot 3 3 |
| `shot 10 10` | Бронирование и исчезновение слота | shot 3 4 |
| `shot 11 11` | Отмена и возврат слота | shot 3 5 |
| `shot 12 12` | Итоговые тесты | shot 3 6 |
| `shot 13 13` | Смешанная нагрузка | shot 4 1 |
| `shot 14 14` | Тяжёлая операция | shot 4 2 |
| `shot 15 15` | Полная серия (долго) | shot 4 3 |
| `shot 16 16` | Итоги и графики | shot 4 4 |
| `shot 17 17` | Git status и инструкция публикации | shot 5 1 |

Использовать можно также `shot03 1 1`. При новом терминале снова выполни source. Для шагов 10–11 новые команды раздельно бронируют и отменяют запись; после команды 10 не надо нажимать Enter для отмены.
Ниже — исходные развернутые команды для справки (вместе с короткими выполнять не нужно).

## shot 1 1 — запуск и исходный объём
```bash
docker compose up -d --build --wait db api
docker compose exec api python -m app.setup_db working
docker compose ps
```

## shot 1 2 — тесты исходной версии
```bash
docker compose exec api python -m pytest -q
```
Один дополнительный тест кеша будет пропущен, пока кеш отключён.

## shot 2 1 — один вызов и журнал SQL (рисунок 1)
```bash
SQL_LOG=1 CACHE_ENABLED=0 docker compose up -d --force-recreate api
docker compose exec api python -m app.probe sql | tee results/sql_before.txt
docker compose logs --tail=20 api
```

## shot 2 2 — исходный план (рисунок 2)
```bash
docker compose exec api python -m app.probe explain | tee results/plan_before.txt
```

## shot 2 3 — создание индексов и новый план
```bash
docker compose exec api python -m app.indexes
docker compose exec api python -m app.probe explain | tee results/plan_after.txt
```

## shot 2 4 — повторный вызов после индексов
```bash
docker compose exec api python -m app.probe sql | tee results/sql_after.txt
```
Сверь total, rows и SHA-256 двух ответов.

## shot 3 1 — расписание без кеша
```bash
CACHE_ENABLED=0 SQL_LOG=0 docker compose up -d --force-recreate api
docker compose exec api python -m app.probe day | tee results/day_without_cache.txt
```
Индексы остаются в базе, измеряется только эффект кеша.

## shot 3 2 — первое и повторное чтение
```bash
CACHE_ENABLED=1 SQL_LOG=0 docker compose up -d --force-recreate api
docker compose exec api python -m app.probe cache | tee results/day_with_cache.txt
```

## shot 3 3 — интерфейс кеша (рисунок 7)
Сразу после предыдущей команды открой http://localhost:20813/api/cache-view, введи demo / demo. Сними ключ и значение. Кеш живёт 60 секунд. Если истёк, повтори предыдущий shot.

## shot 3 4 — два одновременных бронирования, слот исчез
```bash
docker compose exec api python -m app.probe behavior
```
Команда покажет 201 и 409, номер слота и исчезновение. Не нажимай Enter до скриншота. В браузере открой http://localhost:20813, войди demo / demo, выбери услугу 1, специалиста 1, период 02.10.2026–03.10.2026; обнови расписание.

## shot 3 5 — слот вернулся (рисунок 8)
Вернись в тот же терминал и нажми Enter. Команда отменит запись и проверит возврат. Обнови расписание в браузере. Сними терминал и интерфейс.

## shot 3 6 — контракт после изменения
```bash
docker compose exec api python -m pytest -q
```

## shot 4 1 — смешанная нагрузка до/после, ступень 40 RPS
```bash
bash run_stage.sh before mixed 40 30s
bash run_stage.sh after mixed 40 30s
```

## shot 4 2 — тяжёлая операция до/после, ступень 40 RPS
```bash
bash run_stage.sh before heavy 40 30s
bash run_stage.sh after heavy 40 30s
```

## shot 4 3 — остальные ступени, оба сценария
```bash
bash run_series.sh
```
Это длительное испытание: более 30 минут. Оно повторяет основные ступени ДЗ2 и минутные повторы; уже созданные результаты могут быть повторно сняты. Ошибка порога k6 (99) допустима, это результат нагрузки, а не сбой запуска. Сырые метрики, ресурсы и итоги в results/. Не выключай Docker во время серии.
Для ускоренной проверки можно выполнить отдельные пары на 20/45/50/60/80/100/140, но полный набор нужен для отчёта.

## shot 4 4 — таблица результатов и ресурсы
```bash
cat results/comparison.csv
python3 load/graphs.py

cat results/before_mixed_45_60s/resources.txt
cat results/after_mixed_45_60s/resources.txt
```
Скриншоты строк таблицы и ресурсов. Для сравнения используй одинаковые частоты и длительности.

## shot 5 1 — публикация (после проверки)
Исходный репозиторий: https://github.com/karinap5/karina_plokhuta_service
В этой папке скопирована история исходного репозитория. Проверь git status, затем можно сохранить работу в ветку dz3:
```bash
git status --short
git switch -c dz3
git add app tests load compose.yaml run_stage.sh run_series.sh SHOTS.md README_DZ3.md .gitignore
git commit -m "DZ3: optimize schedule queries and cache"
git push -u origin dz3
```
Если ветка уже существует — git switch dz3. Не пушь файлы raw.jsonl и скриншоты.
Ссылка после успешного push: https://github.com/karinap5/karina_plokhuta_service/tree/dz3
