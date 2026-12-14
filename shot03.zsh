# Выполнить один раз в терминале VS Code: source ./shot03.zsh
typeset -g SHOT03_ROOT=${${(%):-%x}:A:h}

_shot03_run() {
    printf '%s' "$(print -P '%n@%m %1~ %#')"
    printf ' %q' "$@"
    printf '\n'
    "$@"
}

_shot03_api() {
    _shot03_run docker compose exec api python -m app.probe "$@"
}

_shot03_wait() {
    local i
    for i in {1..60}; do
        if curl -fsS http://localhost:20813/health >/dev/null 2>&1; then return 0; fi
        sleep 1
    done
    print -u2 'API не запустился за 60 секунд. Проверь docker compose logs api.'
    return 1
}

_shot03_figure() {
    print -r -- "=== ДЗ 3 | shot $1 ==="
    case $1 in
        1) _shot03_run env CACHE_ENABLED=0 SQL_LOG=0 docker compose up -d --build --wait db api &&
           _shot03_run docker compose exec api python -m app.setup_db working &&
           _shot03_run docker compose restart api &&
           _shot03_wait &&
           _shot03_run docker compose ps ;;
        2) _shot03_run docker compose exec api python -m pytest -q ;;
        3) _shot03_run env SQL_LOG=1 CACHE_ENABLED=0 docker compose up -d --force-recreate api &&
           _shot03_wait &&
           { _shot03_api sql | tee results/sql_before.txt } &&
           _shot03_run docker compose logs --tail=20 api ;;
        4) _shot03_api explain | tee results/plan_before.txt ;;
        5) _shot03_run docker compose exec api python -m app.indexes &&
           { _shot03_api explain | tee results/plan_after.txt } ;;
        6) _shot03_api sql | tee results/sql_after.txt ;;
        7) _shot03_run env CACHE_ENABLED=0 SQL_LOG=0 docker compose up -d --force-recreate api &&
           _shot03_wait &&
           { _shot03_api day | tee results/day_without_cache.txt } ;;
        8) _shot03_run env CACHE_ENABLED=1 SQL_LOG=0 docker compose up -d --force-recreate api &&
           _shot03_wait &&
           { _shot03_api cache | tee results/day_with_cache.txt } ;;
        9) _shot03_api cache &&
           _shot03_run open 'http://localhost:20813/api/cache-view' &&
           print -r -- 'Войти demo / demo и снять ключ и значение кеша.' ;;
        10) { _shot03_api book | tee results/booking.txt } &&
            _shot03_run open 'http://localhost:20813' &&
            print -r -- 'В интерфейсе: demo / demo, услуга 1, специалист 1, период 02.10.2026–03.10.2026. Сними отсутствие слота.' ;;
        11) { _shot03_api cancel | tee results/cancel.txt } &&
            print -r -- 'Обнови расписание в браузере и сними возврат слота.' ;;
        12) _shot03_run docker compose exec api python -m pytest -q ;;
        13) _shot03_run bash run_stage.sh before mixed 40 30s &&
            _shot03_run bash run_stage.sh after mixed 40 30s ;;
        14) if [[ -f results/before_heavy_40/metrics.json ]]; then
                _shot03_run cat results/before_heavy_40/metrics.json || return
            else
                _shot03_run bash run_stage.sh before heavy 40 30s || return
            fi
            _shot03_run bash run_stage.sh after heavy 40 30s ;;
        15) _shot03_run bash run_series.sh ;;
        16) _shot03_run cat results/comparison.csv &&
            _shot03_run python3 load/graphs.py &&
            _shot03_run cat results/before_mixed_45_60s/resources.txt &&
            _shot03_run cat results/after_mixed_45_60s/resources.txt ;;
        17) _shot03_run git status --short
            print -r -- 'Публикация вручную после проверки: git switch -c dz3; git add app tests load compose.yaml run_stage.sh run_series.sh shot03.zsh SHOTS.md README_DZ3.md .gitignore .dockerignore; git commit -m "DZ3: optimize schedule queries and cache"; git push -u origin dz3' ;;
    esac
}

shot03() (
    emulate -L zsh
    setopt pipefail
    local first=${1-} last=${2-${1-}} figure
    if [[ $first != <1-17> || $last != <1-17> ]] || (( first > last )); then
        print -u2 'Формат: shot 1 1 или shot03 1 1. Номера: 1–17.'
        return 2
    fi
    builtin cd -- "$SHOT03_ROOT" || return
    mkdir -p results || return
    for ((figure=first; figure<=last; figure++)); do
        _shot03_figure "$figure" || return
    done
)

shot() { shot03 "$@" }
