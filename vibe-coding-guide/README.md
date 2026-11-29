# Роҳнамои касбии Vibe Coding — Аз идея то вебсайти тайёр

Роҳнамои касбӣ бо забони тоҷикӣ оид ба сохтани вебсайтҳо бо Vibe Coding ва Claude Code.
Муаллиф: **Averix | @aliubnabdullo**

- **PDF:** [`Vibe_Coding_Rohnamoi_Tojiki.pdf`](Vibe_Coding_Rohnamoi_Tojiki.pdf) — A4, 90+ саҳифа
- **Сарчашмаи таҳриршаванда:** папкаи [`src/`](src/) (HTML + CSS)

## Сохтор

```
vibe-coding-guide/
├── Vibe_Coding_Rohnamoi_Tojiki.pdf   # натиҷаи тайёр
├── build.py                          # сохтани PDF аз сарчашма
├── fonts/                            # шрифтҳо бо дастгирии пурраи ғ ӣ қ ӯ ҳ ҷ
└── src/
    ├── guide.html                    # муқова, мундариҷа, тартиби бобҳо
    ├── style.css                     # тарҳ, типографика, саҳифаҳо (A4)
    └── chapters/
        ├── 00-about.html             # Дар бораи роҳнамо
        ├── 01-intro.html             # Муқаддима, лоиҳаи намунавӣ, стек
        ├── 02-ai-workflow.html       # Кор бо AI-агент, CLAUDE.md, Git
        ├── s01-planning.html … s10-deploy.html   # 10 марҳила
        ├── 90-concepts.html          # 16 мафҳуми асосӣ
        └── 95-appendix.html          # Қоидаҳо, харитаи промптҳо, луғат
```

## Чӣ тавр PDF-ро аз нав сохтан

```bash
pip install weasyprint
python3 build.py
```

- Матнро дар `src/chapters/*.html` таҳрир кунед; тарҳро дар `src/style.css`.
- Мундариҷа ва рақамҳои саҳифаҳо худкор аз `<h1 id>` ва `<h2 id>` сохта мешаванд.
- Боби навро ҳамчун файл дар `src/chapters/` созед ва дар `src/guide.html` бо
  `<!-- include: chapters/номи-файл.html -->` илова кунед.

## Блокҳои тайёр (барои таҳрир)

| Класс | Намуд |
|---|---|
| `.box.goal / .tip / .warn / .danger / .note / .example` | Блокҳои ранга бо `<span class="label">` |
| `ol.steps` | Қадамҳои рақамгузоришуда |
| `.mistakes > .m` | Хатоҳои маъмул |
| `.prompt > .ph + .pb` | Промпт барои Claude Code |
| `.done > ul.check` | Меъёрҳои анҷоми марҳила |
| `.diagram > .flow > .node / .arrow` | Схемаҳо |
| `.concept` | Корти мафҳум |

## Шрифтҳо

Inter ва Inter Display (SIL OFL), Noto Sans Mono (SIL OFL), DejaVu Sans Mono (озод).
Ҳамаашон дар PDF ҷойгир (embed) карда шудаанд.
