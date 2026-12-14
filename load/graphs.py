import json, math
from pathlib import Path
from collections import defaultdict
results=[json.loads(p.read_text()) for p in Path("results").glob("*/metrics.json")]
for scenario in ("mixed","heavy"):
    grouped=defaultdict(list)
    for r in results:
        if r["scenario"]==scenario and r["duration"]==30:
            grouped[r["version"]].append(r)
    if not grouped["before"] or not grouped["after"]:
        print(scenario,"requires actual paired results");continue
    paired=set(float(r["rate"]) for r in grouped["before"]) & set(float(r["rate"]) for r in grouped["after"])
    if not paired: continue
    xmax=max(paired); ymax=max(500,max(r["p95"] for rows in grouped.values() for r in rows if float(r["rate"]) in paired))
    ymax=math.ceil(ymax/500)*500
    x=lambda v:75+v/xmax*680
    y=lambda v:405-v/ymax*335
    parts=['<svg xmlns="http://www.w3.org/2000/svg" width="820" height="480" viewBox="0 0 820 480">','<rect width="820" height="480" fill="white"/>','<g font-family="Arial" font-size="13" fill="#111">',f'<text x="410" y="25" text-anchor="middle" font-size="19">{"Смешанная нагрузка" if scenario=="mixed" else "Поиск свободных слотов"}</text>']
    for i in range(5):
        val=ymax*i/4; yy=y(val);parts.extend([f'<line x1="75" y1="{yy}" x2="755" y2="{yy}" stroke="#ddd"/>',f'<text x="66" y="{yy+4}" text-anchor="end">{val:g}</text>'])
    for val in sorted(paired):
        xx=x(val);parts.append(f'<text x="{xx}" y="425" text-anchor="middle">{val:g}</text>')
    parts.append(f'<line x1="75" y1="{y(500)}" x2="755" y2="{y(500)}" stroke="#777" stroke-dasharray="6 5"/><text x="760" y="{y(500)-5}" text-anchor="end">500 мс</text>')
    for version,color,label in [("before","#c0392b","До"),("after","#006faf","После")]:
        rows=sorted((r for r in grouped[version] if float(r["rate"]) in paired),key=lambda r:float(r["rate"]))
        points=" ".join(f'{x(float(r["rate"]))},{y(r["p95"])}' for r in rows)
        parts.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3"/>')
        for r in rows:parts.append(f'<circle cx="{x(float(r["rate"]))}" cy="{y(r["p95"])}" r="4" fill="{color}"/>')
        xx=270 if version=="before" else 430;parts.append(f'<line x1="{xx}" y1="453" x2="{xx+30}" y2="453" stroke="{color}" stroke-width="3"/><text x="{xx+36}" y="458">{label}</text>')
    parts.extend(['<text x="75" y="55">p95, мс</text><text x="755" y="443" text-anchor="end">Запросов/с</text>','</g></svg>'])
    file=Path("results")/(scenario+".svg");file.write_text("".join(parts));print(file)
    if scenario=="mixed":
        before=next(r for r in grouped["before"] if float(r["rate"])==xmax);after=next(r for r in grouped["after"] if float(r["rate"])==xmax)
        print(f"Запас до порога: до оптимизации {500-before['p95']:g} мс, после оптимизации {500-after['p95']:g} мс")
