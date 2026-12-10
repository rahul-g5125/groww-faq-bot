# README screenshot guide

Save your screenshots in this directory. The main README already contains
descriptions and commented-out image links at the intended positions. After
adding each file, uncomment its image link and remove the surrounding
`SCREENSHOT` comment.

| Filename | What to capture | Position in the main README |
| --- | --- | --- |
| `welcome-desktop.png` | English welcome screen: branded header, language toggle, scheme categories, all six sample questions, and composer. Use a full-page capture if needed. | Under **A simple place to start**, after its description |
| `factual-answer.png` | Ask “What is the stamp duty on ICICI Prudential Liquid Fund?” Show the question, complete answer card, source link, date, and Copy button. | Under **Answers with evidence** |
| `hindi-mobile.png` | Switch to Hindi at a phone-sized viewport (about 390 CSS pixels wide). Ask “ICICI Prudential Balanced Advantage Fund की Groww रेटिंग क्या है?” Include the language toggle, answer, source/date, and composer. | Under **English and Hindi, on desktop and mobile** |
| `privacy-warning.png` (optional) | Trigger the local privacy warning using fictional text such as `demo@example.invalid`. Capture the amber warning and cleared composer, with no personal information visible. | Under **Facts-first conversations** |

## Capture tips

- Capture the actual running app after it has finished loading.
- Keep source links and dates visible in answer screenshots.
- Use PNG and readable text; avoid stretching or resizing the image unevenly.
- Crop out browser tabs, desktop notifications, and unrelated windows.
- Do not use real personal information for the privacy example.
- Screenshots show a dated observation; do not edit answer values to make them
  appear newer.

Example of an enabled image link:

```markdown
![A factual answer with its source link, date, and Copy button.](docs/images/factual-answer.png)
```

The link above is relative to the root README. Screenshots are optional;
commented placeholders do not display broken images before files are added.
