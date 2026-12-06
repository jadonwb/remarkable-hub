# Paper Pro Notebooks, Color Keys & Layer Conventions

Consistent color and folder habits make the 11.8" Gallery 3 display do real
cognitive work—and make OCR + agent parsing cleaner too.

---

## 1. Keep the Tablet Uncluttered (4 Top-Level Folders)

| Folder on Paper Pro | What lives here                                                                             | Hard Cap           |
| ------------------- | ------------------------------------------------------------------------------------------- | ------------------ |
| `Newspaper`         | Today's Morning Edition PDF (auto-replaced daily)                                           | 1–3 issues         |
| `Reading`           | Current technical/non-fiction book + current German/leisure book                            | **Max 2 books**    |
| `Practice`          | `German Practice`, `Music - Ear Training Log`, `Handwriting & Copywork`, `Words & Spelling` | 4 active logs      |
| `Study`             | `Study Recaps` (Feynman), `Scratch` (distraction catch), `Whiteboard`                       | 3 active notebooks |

Store everything else in `hub-host:~/c/remarkable-hub/staged/` until you finish or
drop an active item.

---

## 2. Color Keys

### German (`German Practice` & Reading)

| Ink                  | Meaning                                | Example                          |
| -------------------- | -------------------------------------- | -------------------------------- |
| **Blue**             | Masculine (`der`)                      | der Tisch, der Klang             |
| **Red**              | Feminine (`die`)                       | die Geige, die Zeit              |
| **Green**            | Neuter (`das`)                         | das Klavier, das Buch            |
| **Yellow highlight** | Separable prefixes & case prepositions | **auf**machen, **mit** (+ Dativ) |
| **Pink / `?`**       | Guessed gender/case for `hub-host` grading | `der?`                           |

### Classical Music & Harmony Analysis

| Ink        | Musical Function                                          |
| ---------- | --------------------------------------------------------- |
| **Blue**   | Tonic (`I`, `vi`, `iii` / `i`, `VI`)                      |
| **Yellow** | Predominant (`IV`, `ii`, `N6`, `+6`)                      |
| **Red**    | Dominant (`V`, `V7`, `vii°`, `V/x`)                       |
| **Green**  | Non-chord tones, suspensions, modulations/pivots          |
| **Black**  | Form labels (A/B/A', phrases, cadences: PAC, IAC, HC, DC) |

### General Technical & Non-Fiction PDFs

| Highlight      | Meaning                                     |
| -------------- | ------------------------------------------- |
| **Yellow**     | Thesis, definition, invariant, or formula   |
| **Blue**       | Concrete example, code, or proof step       |
| **Pink / Red** | Confusion or open question to look up later |
| **Green**      | Connection to another project or concept    |

---

## 3. Music Composition 5-Layer Stack

Keep scores clean and reusable on `grand-staff-10stave.pdf` or Bach scores:

1. **Layer 1:** Base staff / printed score (untouched)
2. **Layer 2:** Rough pencil drafts & alternate voicings
3. **Layer 3:** Final black ink notation
4. **Layer 4:** Color-coded Roman numeral & voice-leading analysis (hide when
   playing)
5. **Layer 5:** Fingerings, bowings, tempo & self-critique notes

---

## 4. Quick Daily Notebook Cards

- **Ear-Training Log (`ear-training-transcription-log.pdf`):** 15–20 min. 10
  interval/chord reps (misses in red), then 1 short 4–8 bar loop in 4 passes:
  Rhythm → Bass/Roots → Melody/Chords → Verify in red.
- **Words & Spelling (`words-and-spelling-log.pdf`):** Triggered by any >2s
  spelling pause or new reading word. Log word + trouble spot, own-words
  meaning, 1 original sentence, and 5× clean spelling drill.
- **German Journal (`german-daily-journal.pdf`):** 5–10 sentences nightly with
  `der`/`die`/`das` ink colors and `?` above guesses. `hub-host` grades it overnight
  and puts corrections + 6 SRS prompts into the next morning's newspaper.
- **KOReader Dictionaries:** Copy `staged/german/koreader-dicts/deu-eng/` and
  `eng-deu/` into KOReader's `data/dict/` on the Paper Pro for instant offline
  tap-to-define while reading German EPUBs.
