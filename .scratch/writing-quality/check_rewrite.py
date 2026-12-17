import re, sys, json, importlib.util
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
t = open(".scratch/writing-quality/rewrite-2026-12-16.md", encoding="utf-8").read()
title = t.splitlines()[0].lstrip("# ").strip()
body = t.split("## 元信息")[0].split("\n", 1)[1]
print("title len", len(title), "| body han", len(re.findall(r"[\u4e00-\u9fff]", body)))
spec = importlib.util.spec_from_file_location("tr", ".agents/skills/newsagg-publish/scripts/title_rules.py")
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)
rules = tr.load_rules(Path(".").resolve())
print("title problems:", tr.check_title(title, rules, growth_engine=True))
blocks = re.findall(r"```json\n(.*?)\n```", t, re.S)
card = json.loads(blocks[-1])
print("card keys:", list(card))
print("missing:", [k for k in ("counter_position", "judgment", "reason", "evidence", "falsifier", "anchors", "novelty", "strongest_objection") if k not in card])
print("internal terms:", [w for w in ("候选池", "探针", "观点卡", "挂卡", "打分", "分拣", "冷却期", "CTR") if w in body])
for w in ("主流说", "随着", "在当今", "下次看到", "不妨", "我们应该", "让我们一起", "综上所述"):
    if w in body:
        print("found banned-ish:", w)
