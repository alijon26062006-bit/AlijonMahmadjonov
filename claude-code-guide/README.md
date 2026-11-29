# Роҳнамои истифодаи дурусти зеҳни сунъӣ барои барномасозӣ бо Claude Code

*Аз навкор то таҳиягари касбӣ — чӣ гуна бо AI дуруст, бехатар ва самаранок кор кардан мумкин аст.*
Муаллиф: **Averix | @aliubnabdullo**

- **PDF:** [`Claude_Code_AI_Programming_Guide_TJ.pdf`](Claude_Code_AI_Programming_Guide_TJ.pdf) — A4
- **Сарчашмаи таҳриршаванда:** [`src/`](src/) (HTML + CSS), 16 боб + иловаҳо
- **Фактҳои санҷидашудаи Claude Code:** [`docs/claude-code-facts.md`](docs/claude-code-facts.md) —
  ҳамаи фармонҳо ва имкониятҳо бо ҳуҷҷатҳои расмӣ (code.claude.com/docs) санҷида шудаанд.
  Пеш аз нашри нав онҳоро аз нав тафтиш кунед.

## Сохтор

```
claude-code-guide/
├── Claude_Code_AI_Programming_Guide_TJ.pdf
├── build.py                 # сохтани PDF
├── docs/claude-code-facts.md
├── fonts/                   # Inter, Noto Sans Mono, DejaVu Sans Mono (ғ ӣ қ ӯ ҳ ҷ)
└── src/
    ├── guide.html           # муқова, мундариҷа, тартиби бобҳо
    ├── style.css            # тарҳ: A4, колонтитулҳо, блокҳо
    └── chapters/
        ├── 00-front.html    # Дар бораи китоб
        ├── ch01.html … ch16.html
        └── 99-end.html      # Варақаи фармонҳо, луғат, хотима
```

## Сохтани PDF

```bash
pip install weasyprint
python3 build.py
```

Мундариҷа ва рақамҳои саҳифаҳо худкор аз `<h1 id>` ва `<h2 id>` сохта мешаванд.
Сарлавҳаҳои `<h2>` бе `id` (қисмҳои стандартии боб) ба мундариҷа дохил намешаванд.

## Сохтори ҳар боб

`.chead` (сарлавҳаи боб) → мавзӯъҳо (`h2 id`) → «Вазъияти амалӣ» (`.box.case`) →
«Дастури қадам ба қадам» (`ol.steps`) → «Нодуруст ва дуруст» (`.cols .card.bad/.good`) →
«Промпт барои нусхабардорӣ» (`.prompt`) → «Хатоҳои маъмули навкорон» (`.mistakes`) →
«Санҷиши дониш» (`.done ul.check`) → «Супориши амалӣ» (`.box.task`).
