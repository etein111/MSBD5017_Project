# 05 · Presentation materials

Everything needed to deliver the agent part of the interim report (~2 minutes).

| File | Use |
|---|---|
| `agent_track_deck.html` | 5-slide deck, white theme, arrow keys to page. Open in a browser; it is self-contained. |
| `agent_slides_2min.md` | The spoken script, slide by slide, with Chinese notes and backup facts. |
| `interim_report_qa.md` | 40 anticipated questions and short English answers. |
| `explain_in_plain_words.md` | A no-jargon explanation of the whole project, for anyone outside it. |

## Where the agent part sits in the team deck

```
1 Problem + overview      (Ye Chuan, ~30 s)
2 Data / PIT              (Zhang Xinjie, 2 min)
3 Agent                   (Ye Chuan, 2 min)   ← these slides
4 Contract + verification (Zhang Pei, 2 min)
5 Results + next steps
```

## The one thing to say if time is short

> The agent **chooses, it does not compute**: the model picks one of seven
> templates and a threshold, and a deterministic executor turns that into a
> signal anyone can replay. On real data with a real model, every committed
> signal passed all four verification levels.

## The one number to land

> **104 / 104** signals reused byte-for-byte when anchoring, **100%** fully
> verifiable, and **zero** change in outcome.

## If asked "what did the AI actually contribute?"

It chose the template, the direction and the threshold, and it did so
*differently per cutoff* — four distinct templates across each window, with a
wide theta spread. It did not, however, beat the simple rule baseline; that is
reported as measured.
