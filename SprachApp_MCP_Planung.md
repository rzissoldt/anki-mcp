# Sprachlern-App: Lokale Vocabulary Engine + MCP-Agent

## Ziel

Dieses Dokument beschreibt die technische Planung für eine Sprachlern-App, die den persönlichen Anki-Wortschatz eines Nutzers mit lokalen lexikalischen und semantischen Datenquellen anreichert und einem LLM über einen MCP-Server als Werkzeugschicht zur Verfügung stellt.

Die zentrale Idee ist:

- Anki liefert den persönlichen Kenntnisstand.
- SUBTLEX-CH liefert reale Worthäufigkeit und POS-bezogene Nutzungsdaten.
- OpenHowNet liefert Senses, Sememes, semantische Beziehungen und semantische Rollen.
- Eine lokale Vocabulary Engine führt diese Informationen zusammen.
- Ein MCP-Server stellt wenige, aber mächtige Tools bereit.
- Ein LLM-Agent entscheidet selbst, welche Tools er wann und wie oft aufruft.
- Das LLM generiert erst dann einen Satz, wenn genug passende und bekannte Wörter gefunden wurden.

Das System soll nicht einfach zufällige Vokabeln an ein LLM geben, sondern dem Agenten ermöglichen, iterativ eine semantisch und grammatisch sinnvolle Wortmenge zusammenzustellen.

---

# 1. Grundarchitektur

```text
┌─────────────────────────────────────┐
│             LANGUAGE AGENT          │
│                                     │
│ - entscheidet über Tool Calls       │
│ - plant Satzstruktur                │
│ - wählt Grammatik                   │
│ - entscheidet, wann genug Kontext   │
│   vorhanden ist                     │
│ - generiert finalen Satz            │
└─────────────────┬───────────────────┘
                  │
                  │ MCP
                  ▼
┌─────────────────────────────────────┐
│            MCP SERVER               │
│                                     │
│ - sample_vocabulary                 │
│ - inspect_vocabulary                │
│ - find_related_vocabulary           │
│ - find_compatible_vocabulary        │
│ - evaluate_word_set                 │
│ - record_generated_example          │
└─────────────────┬───────────────────┘
                  │
                  ▼
┌─────────────────────────────────────┐
│         VOCABULARY ENGINE           │
│                                     │
│ - Ranking                           │
│ - Filtering                         │
│ - Semantic Search                   │
│ - Anki Scoring                      │
│ - Frequency Scoring                 │
│ - POS / Sense Handling              │
│ - Semantic Compatibility            │
└──────┬────────────┬────────────┬────┘
       │            │            │
       ▼            ▼            ▼
     Anki       SUBTLEX-CH   OpenHowNet
```

Alle drei Datenquellen sollen lokal nutzbar sein.

Der LLM-Agent darf extern laufen, muss aber nicht. Die Vocabulary Engine soll vollständig offline funktionieren.

---

# 2. Leitprinzipien

## 2.1 Agent entscheidet, Backend berechnet

Der MCP-Server soll keine komplexe agentische Planung übernehmen.

Er soll:

- Daten suchen
- Kandidaten filtern
- Rankings berechnen
- semantische Beziehungen bestimmen
- Nutzerdaten aus Anki auswerten
- strukturierte Ergebnisse liefern

Der LLM-Agent soll dagegen entscheiden:

- welche Wörter noch fehlen
- ob ein Set semantisch sinnvoll ist
- ob ein weiterer Tool Call nötig ist
- welche Grammatik verwendet werden soll
- wann genug Material für einen natürlichen Satz vorhanden ist

---

## 2.2 Wenige mächtige Tools statt vieler Mikro-Tools

Nicht bauen:

```text
get_pos()
get_frequency()
get_anki_score()
get_sememes()
get_sense()
get_similarity()
```

Stattdessen z. B.:

```text
inspect_vocabulary()
```

welches alle relevanten Informationen in einem Call liefert.

Ziel:

- weniger Tool Calls
- weniger Latenz
- weniger Tokenverbrauch
- einfachere Agent-Orchestrierung

---

## 2.3 Sense-basierte Modellierung

Ein chinesisches Wort darf nicht als genau eine Bedeutung behandelt werden.

Beispiel:

```text
苹果
```

kann u. a. bedeuten:

- Apfel
- Apfelbaum
- Apple als Marke
- iPhone

Deshalb muss intern zwischen

```text
Word
```

und

```text
Sense
```

unterschieden werden.

OpenHowNet Sense IDs sollen soweit möglich erhalten bleiben.

---

# 3. Datenquellen

## 3.1 Anki

Anki ist die Quelle für den persönlichen Lernstand.

Pro Karte bzw. Wort sollen nach Möglichkeit gespeichert werden:

```text
word
deck
note_id
card_id
review_count
lapses
interval
ease
due
last_review
state
maturity
```

Zusätzlich soll die App daraus einen eigenen normierten Familiarity Score erzeugen:

```text
0.0 = praktisch unbekannt
1.0 = sehr sicher bekannt
```

Beispiel:

```json
{
  "word": "比赛",
  "familiarity": 0.86,
  "review_count": 12,
  "interval_days": 38,
  "lapses": 1
}
```

Der Familiarity Score soll nicht direkt an ein einzelnes Anki-Feld gekoppelt sein.

Er soll aus mehreren Faktoren berechnet werden.

---

# 4. SUBTLEX-CH

SUBTLEX-CH soll lokal importiert werden.

Es dient primär für:

- reale Worthäufigkeit
- Frequenzrang
- eventuell POS-Verteilungen
- Gewichtung beim Sampling
- Erkennen sehr ungewöhnlicher oder seltener Wörter

Wichtig:

SUBTLEX-Frequenz bedeutet reale Sprachhäufigkeit.

Diese darf nicht mit OpenHowNet-Sememe-Häufigkeiten vermischt werden.

Beispielstruktur:

```json
{
  "word": "参加",
  "frequency": 0.000421,
  "frequency_rank": 812,
  "frequency_percentile": 0.94,
  "pos_distribution": {
    "verb": 0.92,
    "noun": 0.08
  }
}
```

Für Rankings sollte intern bevorzugt mit normalisierten Scores gearbeitet werden:

```text
0.0 - 1.0
```

---

# 5. OpenHowNet

OpenHowNet soll lokal installiert und die Core-Daten lokal gehalten werden.

## 5.1 Zu speichernde Informationen

Für jeden Sense sollen mindestens gespeichert werden:

```text
sense_id
zh_word
en_word
zh_pos
en_pos
definition
sememe_list
sememe_tree
```

Optional, falls in den Rohdaten verfügbar:

```text
sentiment
examples_zh
examples_en
remarks
```

---

## 5.2 Sememes

Sememes sollen nicht nur als flache Tags behandelt werden.

Beispiel:

```text
吃
→ consume
→ agent = human
→ patient = food
```

Der Sememe Tree soll als strukturierte Information erhalten bleiben.

Daraus können später semantische Rollen abgeleitet werden.

---

## 5.3 Sememe Relations

Folgende Beziehungen sollen berücksichtigt werden:

```text
hypernym
hyponym
antonym
converse
```

Diese können für semantische Expansion verwendet werden.

Beispiel:

```text
fruit
  ↓
apple
```

oder:

```text
vehicle
  ↓
car
```

---

## 5.4 Semantische Ähnlichkeit

OpenHowNet soll verwendet werden, um semantisch verwandte Wörter bzw. Senses zu finden.

Wichtig:

Semantic Similarity und Semantic Compatibility sind zwei verschiedene Dinge.

Beispiel Similarity:

```text
苹果
香蕉
梨
桃
```

Diese Wörter sind ähnlich.

Aber für einen Satz ist eventuell wichtiger:

```text
孩子
吃
苹果
```

Diese Wörter sind nicht alle ähnlich, aber semantisch kompatibel.

Die Vocabulary Engine muss deshalb langfristig beide Konzepte getrennt behandeln.

---

# 6. Eigene Domain-Taxonomie

OpenHowNet liefert keine direkt lernorientierte Taxonomie wie:

```text
SPORT
HEALTH
FOOD
TRAVEL
```

Diese soll selbst definiert werden.

Startvorschlag:

```text
GENERAL
FOOD
HEALTH
SPORT
WORK
EDUCATION
TRAVEL
TRANSPORT
SHOPPING
RELATIONSHIPS
FAMILY
HOME
NATURE
ANIMALS
TECHNOLOGY
FINANCE
EMOTIONS
COMMUNICATION
POLITICS
TIME
WEATHER
```

Die Zuordnung soll bevorzugt über Sememes erfolgen.

Da OpenHowNet nur einige tausend Sememe-Typen hat, kann ein einmaliger Mapper gebaut werden:

```text
Sememe
    ↓
Domain Mapping
```

Beispiele:

```text
fruit        → FOOD, NATURE
disease      → HEALTH
doctor       → HEALTH, WORK
competition  → SPORT
vehicle      → TRANSPORT
money        → FINANCE
```

Die Domain-Klassifikation soll nicht für jedes Wort separat durch ein LLM erzeugt werden, wenn sie über Sememes propagiert werden kann.

---

# 7. Datenmodell

Empfohlene Tabellen:

## words

```text
id
simplified
traditional
normalized
pinyin
```

## senses

```text
id
word_id
source
source_sense_id
zh_gloss
en_gloss
zh_pos
en_pos
definition
sentiment
```

## sememes

```text
id
name_en
name_zh
frequency
```

## sense_sememes

```text
sense_id
sememe_id
role
parent_sememe_id
depth
```

## sememe_relations

```text
source_sememe_id
relation
target_sememe_id
```

## domains

```text
id
name
```

## sememe_domains

```text
sememe_id
domain_id
weight
```

## subtlex

```text
word_id
frequency
frequency_rank
frequency_percentile
pos_distribution_json
```

## anki_vocabulary

```text
word_id
deck
note_id
card_id
review_count
lapses
interval_days
ease
due
last_review
familiarity_score
```

## generated_examples

```text
id
created_at
sentence
translation
grammar_pattern
difficulty
metadata_json
```

## generated_example_words

```text
example_id
word_id
role
is_target_word
```

---

# 8. Word-to-Sense Matching

Dies ist ein wichtiger Teil des Systems.

Ein Anki-Eintrag soll möglichst einem oder mehreren OpenHowNet-Senses zugeordnet werden.

Wenn Anki nur das chinesische Wort enthält:

```text
苹果
```

ist Sense Matching unsicher.

Wenn zusätzlich eine Bedeutung vorhanden ist:

```text
苹果
Apfel
```

kann die Bedeutung für Sense Disambiguation verwendet werden.

Vorgehen:

```text
1. Chinese exact match
2. English/German meaning match
3. POS match
4. optional embedding similarity
5. confidence score
```

Resultat:

```json
{
  "word": "苹果",
  "sense_id": "244397",
  "confidence": 0.93
}
```

Unklare Matches sollen nicht hart erzwungen werden.

---

# 9. Familiarity Score

Der Familiarity Score soll normalisiert sein:

```text
0.0 - 1.0
```

Mögliche Faktoren:

```text
review_count
interval
lapse_rate
ease
recency
due_state
manual overrides
```

Beispiel:

```text
familiarity =
    0.30 * normalized_interval
  + 0.25 * success_rate
  + 0.20 * review_depth
  + 0.15 * ease_score
  + 0.10 * recency_score
```

Die exakte Formel soll konfigurierbar bleiben.

---

# 10. Sampling-Strategien

`sample_vocabulary` soll unterschiedliche Lernstrategien unterstützen.

## comfort

Bevorzugt sehr bekannte Wörter.

Gut für:

- leichte Sätze
- Grammatiktraining
- Fokus auf Satzstruktur

## challenge

Bevorzugt schwächere Wörter.

Gut für:

- Wiederholung
- gezieltes Training

## balanced

Mischung verschiedener Kenntnisstände.

## due

Priorisiert aktuelle Anki-Due-Wörter.

## reinforcement

Empfohlener Default.

Beispiel:

```text
3 sehr bekannte Wörter
1 mittelmäßig bekanntes Wort
1 schwaches Zielwort
```

Dadurch wird ein schwieriges Wort in bekannten Kontext eingebettet.

---

# 11. Ranking

Für Kandidaten soll ein kombinierter Score verwendet werden.

Beispiel:

```text
score =
    0.40 * semantic_compatibility
  + 0.25 * learning_priority
  + 0.20 * lexical_frequency
  + 0.15 * diversity
```

Gewichte müssen konfigurierbar sein.

Zusätzliche mögliche Faktoren:

```text
semantic_similarity
domain_match
pos_fit
semantic_role_fit
sentence_novelty
recent_usage_penalty
target_word_bonus
```

---

# 12. MCP Tools

Der MCP-Server soll im MVP ungefähr 6 Tools bereitstellen.

---

## 12.1 sample_vocabulary

Zweck:

Eine persönliche Vokabelverteilung für die vom Agenten geplanten Wortarten laden.

Der Agent wählt zunächst selbst eine Satzart und leitet daraus die benötigten
POS-Slots ab. Das Backend wählt keine Satzart und enthält im ersten Slice keinen
Grammatikmuster-Katalog.

Input:

```json
{
  "slots": [
    {"pos": "noun", "count": 2},
    {"pos": "verb", "count": 1},
    {"pos": "time", "count": 1}
  ],
  "strategy": "reinforcement",
  "min_familiarity": 0.0,
  "max_familiarity": 1.0,
  "seed": null
}
```

Output:

```json
{
  "slots": [
    {
      "pos": "verb",
      "candidates": [
        {
          "word": "参加",
          "pinyin": "can1 jia1",
          "meaning": "to participate"
        }
      ]
    }
  ],
  "warnings": []
}
```

Die Ziehung erfolgt gewichtet und ohne Duplikate. Ein optionaler `seed` macht
Tests und Debugging reproduzierbar. POS kommt primär aus SUBTLEX-CH und fällt
bei fehlenden Daten auf OpenHowNet zurück. Familiarity, Frequenz, POS-Konfidenz
und die einzelnen Score-Komponenten werden nur intern für die Auswahl verwendet
und nicht an das Modell übertragen.

---

## 12.2 inspect_vocabulary

Zweck:

Mehrdeutigkeit oder fehlende lexikalische Informationen zu einem oder mehreren
Wörtern auflösen. Dieses Tool ist ein seltener Fallback nach `sample_vocabulary`
und dem optionalen `find_related_vocabulary`, kein Teil des Standardflusses.

Input:

```json
{
  "words": ["比赛", "参加", "朋友"]
}
```

Kompakter Output:

```json
{
  "words": [
    {
      "word": "比赛",
      "found": true,
      "known": true,
      "pinyin": "bi3 sai4",
      "meanings": ["competition; match"],
      "pos": ["noun", "verb"],
      "sememes": ["event"]
    }
  ]
}
```

Rohe SUBTLEX-Datensätze, Anki-Decks und -Tags, Sense-IDs, HowNet-Definitionen,
leere Beispiele und doppelte Senses werden nicht an das Modell übertragen.

---

## 12.3 find_related_vocabulary

Zweck:

Semantisch ähnliche bzw. benachbarte Wörter finden.

Input:

```json
{
  "seed_words": ["比赛", "参加"],
  "only_known": true,
  "min_familiarity": 0.5,
  "limit": 15
}
```

Backend:

```text
OpenHowNet
    ↓
gemeinsame Sememe
    ↓
SUBTLEX filter
    ↓
Anki join
    ↓
ranking
    ↓
Top N
```

Dieser Call bleibt bewusst von `sample_vocabulary` getrennt. Im ersten Slice
wird semantische Ähnlichkeit aus gemeinsamen importierten OpenHowNet-Sememen
berechnet. Taxonomie-Triple, Embeddings und grammatische Kompatibilität folgen
später.

---

## 12.4 find_compatible_vocabulary

Wichtiger als reine Similarity.

Zweck:

Wörter finden, die eine semantische Rolle in einer geplanten Satzstruktur erfüllen.

Input:

```json
{
  "context_words": ["吃", "苹果"],
  "desired_role": "agent",
  "only_known": true,
  "limit": 10
}
```

Output:

```json
[
  {
    "word": "孩子",
    "compatibility": 0.91,
    "familiarity": 0.84
  },
  {
    "word": "朋友",
    "compatibility": 0.82,
    "familiarity": 0.97
  }
]
```

---

## 12.5 evaluate_word_set

Zweck:

Bewerten, ob eine Wortmenge bereits für einen Satz geeignet ist.

Input:

```json
{
  "words": [
    "朋友",
    "参加",
    "学校",
    "比赛",
    "昨天"
  ]
}
```

Output:

```json
{
  "semantic_coherence": 0.89,
  "frequency_score": 0.92,
  "known_ratio": 1.0,
  "possible_structures": [
    {
      "predicate": "参加",
      "agent": ["朋友"],
      "event_object": ["比赛"],
      "location": ["学校"],
      "time": ["昨天"]
    }
  ],
  "missing_roles": [],
  "warnings": []
}
```

---

## 12.6 record_generated_example

Zweck:

Generierte Beispiele speichern.

Input:

```json
{
  "sentence": "我的朋友昨天在学校参加了一个比赛。",
  "translation": "Mein Freund hat gestern in der Schule an einem Wettkampf teilgenommen.",
  "words": [
    "朋友",
    "昨天",
    "学校",
    "参加",
    "比赛"
  ],
  "target_words": [
    "比赛"
  ],
  "grammar_pattern": "了"
}
```

Später nutzbar für:

```text
Wiederholungen vermeiden
Lernhistorie
Qualitätsmetriken
Personalisiertes Sampling
```

---

# 13. Agent Loop

Beispielablauf:

```text
User:
"Generiere mir einen Übungssatz."

        ↓

Agent
        ↓
Agent wählt eine Satzart (zunächst zufällig)
und leitet benötigte POS-Slots ab.

        ↓

sample_vocabulary(
    slots=[
        {"pos": "noun", "count": 2},
        {"pos": "verb", "count": 1},
        {"pos": "time", "count": 1}
    ],
    strategy="reinforcement"
)

        ↓

比赛
参加
朋友
昨天
重要

        ↓

Agent Reasoning:
"参加 + 比赛 passen gut.
Ich möchte das Themenfeld optional erweitern."

        ↓
find_related_vocabulary(
    seed_words=["参加", "比赛"],
    only_known=true,
    limit=10
)

        ↓

训练
运动
球队

        ↓

Agent:
"运动 ist semantisch verwandt und bereits gelernt.
Ich nehme es nur, wenn es zum geplanten Satz passt."

        ↓

inspect_vocabulary(...)

        ↓

Agent prüft Metadaten und erzeugt den Satz.

        ↓

Agent generiert:

我的朋友昨天参加了一个很重要的比赛。
```

`find_compatible_vocabulary` und `evaluate_word_set` erweitern diesen Ablauf
in einem späteren Slice. Die ersten MCP-Tools sind `sample_vocabulary`,
`inspect_vocabulary` und `find_related_vocabulary`.

---

# 14. Tool-Call Limits

Der Agent soll nicht unbegrenzt explorieren.

Empfohlene Limits:

```text
max_tool_calls_per_sentence = 8
max_semantic_expansions = 3
max_candidates_per_tool = 20
```

Agent Instruction:

```text
Stop retrieving vocabulary when:
- at least one plausible predicate exists
- required semantic participants exist
- the majority of words are known to the learner
- the set is semantically coherent
- enough material for one natural sentence is available

Do not perform additional searches only for marginal improvements.
```

---

# 15. Semantic Similarity vs Compatibility

Diese Trennung ist zentral.

## Similarity

```text
苹果
香蕉
梨
桃
```

Gut für:

- Themencluster
- Vokabelgruppen
- semantische Exploration

## Compatibility

```text
孩子
吃
苹果
```

Gut für:

- Satzbau
- Argumentstruktur
- natürliche Kombinationen

Für den Sentence Generator soll Compatibility höher priorisiert werden als reine Similarity.

---

# 16. Lokale Verarbeitung

Ziel:

Alle Lexikon- und Lerndaten lokal verarbeiten.

```text
OpenHowNet
    → lokal

SUBTLEX-CH
    → lokal

Anki
    → lokal

Vocabulary DB
    → lokal

MCP Server
    → lokal

LLM
    → optional remote oder lokal
```

Damit entstehen:

- geringe Latenz
- kein externer Lexikon-API-Zwang
- reproduzierbare Ergebnisse
- gute Datenschutz-Eigenschaften
- einfache Tests

---

# 17. Vorberechnungen

OpenHowNet sollte nicht bei jedem Request vollständig traversiert werden.

Beim Import bzw. als Offline-Job vorberechnen:

```text
word → senses
sense → sememes
sense → domains
sense → semantic neighbors
sense → possible roles
word → normalized POS
word → frequency percentile
word → familiarity score
```

Optional später:

```text
top semantic neighbors per sense
top compatible roles
domain clusters
embedding vectors
```

---

# 18. Datenbank

Für den MVP:

```text
SQLite
```

ist ausreichend.

Vorteile:

- lokal
- einfach
- keine Infrastruktur
- leicht mit Python/TypeScript nutzbar
- perfekt für Single-User-Desktop-App

Später optional:

```text
PostgreSQL
```

wenn Multi-User oder Serverbetrieb relevant wird.

---

# 19. Empfohlener Tech Stack

Eine mögliche Umsetzung:

```text
Python
FastMCP oder offizielles MCP SDK
SQLite
SQLAlchemy oder SQLModel
OpenHowNet Python Package
pandas / polars für Import
AnkiConnect oder direkter Collection-Export
```

Alternativ kann der MCP-Server in TypeScript gebaut werden.

Da OpenHowNet bereits Python-nativ ist, ist Python für den ersten Prototyp wahrscheinlich einfacher.

---

# 20. MVP Roadmap

## Phase 1 — Daten importieren

TODO:

- [ ] OpenHowNet installieren
- [ ] OpenHowNet Core Data lokal herunterladen
- [ ] einige Beispielwörter abfragen
- [ ] SUBTLEX-CH herunterladen
- [ ] SUBTLEX-CH lokal importieren
- [ ] SQLite Schema anlegen
- [ ] Anki-Daten einlesen
- [ ] Familiarity Score prototypisch berechnen

Definition of Done:

Für ein Wort wie `比赛` kann lokal ausgegeben werden:

```json
{
  "word": "比赛",
  "anki": {},
  "subtlex": {},
  "hownet": {}
}
```

---

## Phase 2 — Unified Vocabulary Layer

TODO:

- [ ] Word Normalization
- [ ] OpenHowNet Sense Import
- [ ] Sememe Import
- [ ] POS Normalisierung
- [ ] SUBTLEX Merge
- [ ] Anki Merge
- [ ] Sense Matching
- [ ] Confidence Score

Definition of Done:

Ein einzelner DB-Lookup liefert alle Metadaten eines Nutzerwortes.

---

## Phase 3 — Semantic Search

TODO:

- [ ] Sememe Neighbor Search
- [ ] semantic similarity
- [ ] semantic compatibility
- [ ] Ranking
- [ ] Anki Familiarity Filter
- [ ] SUBTLEX Frequency Filter

Definition of Done:

Input:

```text
比赛 + 参加
```

liefert sinnvolle bekannte Wörter wie:

```text
学校
朋友
运动
体育馆
```

mit Scores.

---

## Phase 4 — MCP Server

TODO:

- [ ] sample_vocabulary
- [ ] inspect_vocabulary
- [ ] find_related_vocabulary
- [ ] find_compatible_vocabulary
- [ ] evaluate_word_set
- [ ] record_generated_example

Definition of Done:

Ein MCP-kompatibler Client kann alle sechs Tools lokal aufrufen.

---

## Phase 5 — Agent Prompt

System Prompt entwickeln.

Der Agent soll:

```text
1. Lernziel bestimmen
2. initiale Wörter samplen
3. Wörter inspizieren
4. fehlende semantische Rollen erkennen
5. bei Bedarf passende Wörter suchen
6. Wortset evaluieren
7. stoppen, sobald genug Material vorhanden ist
8. natürlichen chinesischen Satz generieren
9. Übersetzung und kurze Erklärung liefern
10. Beispiel speichern
```

---

## Phase 6 — Qualität

Metriken:

```text
known_word_ratio
target_word_count
semantic_coherence
average_frequency
sentence_length
grammar_level
new_word_count
duplicate_sentence_similarity
tool_calls_per_sentence
```

Zielwerte konfigurierbar machen.

---

# 21. Beispiel für Ziel-Agent-Verhalten

Input:

```text
Erzeuge einen Satz für mittlere Schwierigkeit.
```

Agent:

```text
Tool 1:
sample_vocabulary(
  strategy="reinforcement",
  count=5
)
```

Ergebnis:

```text
比赛
参加
昨天
朋友
重要
```

Agent erkennt:

```text
predicate = 参加
object/event = 比赛
agent = 朋友
time = 昨天

location fehlt optional
```

Tool 2:

```text
find_compatible_vocabulary(
  context_words=["参加", "比赛"],
  desired_role="location",
  only_known=true
)
```

Ergebnis:

```text
学校 0.88
体育馆 0.93
公园 0.64
```

Anki:

```text
学校 familiarity=0.97
体育馆 familiarity=0.21
```

Agent wählt:

```text
学校
```

Tool 3:

```text
evaluate_word_set(...)
```

Resultat:

```text
coherence=0.91
missing_roles=[]
```

Agent stoppt Tool Calls.

Output:

```text
我的朋友昨天在学校参加了一个很重要的比赛。
```

---

# 22. Nicht-Ziele für MVP

Noch nicht implementieren:

- komplexe Multi-Agent-Systeme
- automatische Grammatik-Curricula
- Speech-to-Text
- Text-to-Speech
- Aussprachebewertung
- HSK-Level-Klassifikation
- automatische Dialogsimulation
- große Vektor-Datenbank
- Web-Suche
- Cloud-Datenbank
- Multi-User-Verwaltung

Diese Themen erst nach funktionierendem Vocabulary-MCP.

---

# 23. Erweiterungen nach MVP

Mögliche spätere Features:

## Grammar Constraints

Agent bekommt:

```text
required_grammar = "虽然...但是..."
```

und sucht passende Wörter.

## Domain Training

```text
domain = HEALTH
```

Agent sucht bevorzugt:

```text
医院
医生
药
感冒
发烧
```

## Target Vocabulary

```text
target_word = 发烧
```

Agent baut bekannten Kontext darum.

## Conversational Mode

Mehrere Sätze mit konsistentem Thema.

## Semantic Diversity

Verhindert immer gleiche Wortkombinationen.

## Sentence Memory

Bereits erzeugte Sätze werden berücksichtigt.

## Error-aware Practice

Fehler des Nutzers beeinflussen Familiarity und Sampling.

---

# 24. Wichtige Architekturentscheidung

Die Vocabulary Engine soll unabhängig vom LLM bleiben.

Sie soll deterministisch über MCP nutzbar sein.

```text
LLM austauschbar
MCP stabil
Vocabulary Engine stabil
lokale Daten stabil
```

Dadurch können später beliebige Hosts verwendet werden:

```text
ChatGPT
Claude
Cursor
LibreChat
eigene Web-App
lokales Modell
```

ohne die Daten- und Suchlogik neu zu bauen.

---

# 25. Erste konkrete Implementierungsaufgaben für den Coding-Agenten

Bitte in dieser Reihenfolge umsetzen:

- [ ] Projektstruktur erstellen
- [ ] SQLite Schema definieren
- [ ] OpenHowNet lokal integrieren
- [ ] Test-Lookup für 10 chinesische Wörter
- [ ] SUBTLEX-CH Importer bauen
- [ ] Anki Importer / Adapter bauen
- [ ] Unified `VocabularyEntry` Modell definieren
- [ ] Familiarity Score implementieren
- [ ] `inspect_vocabulary()` als normale Python-Funktion bauen
- [ ] `sample_vocabulary()` implementieren
- [ ] semantische Nachbarn aus OpenHowNet extrahieren
- [ ] `find_related_vocabulary()` implementieren
- [ ] erste Heuristik für `find_compatible_vocabulary()` implementieren
- [ ] `evaluate_word_set()` implementieren
- [ ] Unit Tests
- [ ] MCP-Layer erst danach darüberlegen
- [ ] sechs MCP Tools exposen
- [ ] lokalen End-to-End-Test durchführen
- [ ] Beispiel-Agent-Prompt erstellen

---

# 26. Erfolgsdefinition

Das MVP ist erfolgreich, wenn folgender Ablauf vollständig lokal möglich ist:

```text
Anki Vocabulary
      ↓
Sample
      ↓
OpenHowNet Semantic Expansion
      ↓
SUBTLEX Frequency Ranking
      ↓
Anki Familiarity Filtering
      ↓
Semantic Compatibility
      ↓
MCP Tool Result
      ↓
LLM Agent
      ↓
Natural Chinese Practice Sentence
```

Der Agent soll dabei mehrere MCP Tool Calls durchführen können und selbst entscheiden, wann genügend Kontext vorhanden ist.

Das Ziel ist nicht, dem LLM maximale Freiheit ohne Struktur zu geben.

Das Ziel ist:

```text
LLM = planner
MCP = tool interface
Vocabulary Engine = deterministic intelligence layer
OpenHowNet = semantic knowledge
SUBTLEX = usage knowledge
Anki = personal knowledge
```

Diese Trennung soll während der gesamten Implementierung beibehalten werden.

---

# 27. Anki Server Integration

Der neue MCP-Server soll nicht nur mit einmalig exportierten Anki-Daten arbeiten, sondern sich aktiv mit einem laufenden Anki-System verbinden können.

Für den MVP soll ein abstrahierter `AnkiProvider` definiert werden, damit die konkrete Transportmethode später austauschbar bleibt.

Empfohlene erste Implementierung:

```text
Anki Desktop
    ↓
AnkiConnect HTTP API
    ↓
AnkiProvider
    ↓
Local Vocabulary DB
    ↓
MCP Tools
```

Alternativ kann später ein eigener Anki-Server oder eine andere API angebunden werden.

Wichtig:

Die restliche Anwendung darf nicht direkt von AnkiConnect abhängen.

Stattdessen:

```python
class AnkiProvider:
    def list_decks(...)
    def find_notes(...)
    def get_notes(...)
    def get_cards(...)
    def get_scheduling_info(...)
    def get_review_history(...)
    def sync_vocabulary(...)
```

Dadurch bleibt die Architektur austauschbar.

---

# 28. Anki Connection Configuration

Konfiguration über Environment Variables oder lokale Config-Datei.

Beispiel:

```env
ANKI_PROVIDER=ankiconnect
ANKI_CONNECT_URL=http://127.0.0.1:8765
ANKI_CONNECT_TIMEOUT_SECONDS=10
ANKI_DECK_FILTER=Chinese
```

Optional:

```env
ANKI_API_KEY=
ANKI_SYNC_ON_START=true
```

Keine Anki-Zugangsdaten oder API-Schlüssel dürfen hart im Code liegen.

---

# 29. Anki Import Pipeline

Der Import soll idempotent sein.

Das bedeutet:

```text
derselbe Import mehrfach
→ keine Duplikate
→ bestehende Records werden aktualisiert
```

Import-Pipeline:

```text
Anki Server
    ↓
Deck Discovery
    ↓
Notes laden
    ↓
Cards laden
    ↓
Scheduling-Daten laden
    ↓
relevante Vocabulary-Felder extrahieren
    ↓
Normalisierung
    ↓
Word/Sense Matching
    ↓
Local DB Upsert
```

Der Import muss zwischen folgenden Ebenen unterscheiden:

```text
Note
Card
Vocabulary Item
```

Eine Note kann mehrere Cards erzeugen.

Mehrere Cards können dieselbe Vokabel repräsentieren.

Die lokale Vocabulary Engine soll deshalb nicht einfach `card_id == word_id` annehmen.

---

# 30. Anki Note Mapping

Die Anwendung darf nicht voraussetzen, dass jeder Nutzer exakt dieselben Feldnamen verwendet.

Stattdessen soll ein konfigurierbares Mapping existieren.

Beispiel:

```yaml
anki:
  deck: "Chinese"
  fields:
    chinese:
      - Hanzi
      - Chinese
      - Expression

    meaning:
      - Meaning
      - German
      - English

    pinyin:
      - Pinyin
      - Reading
```

Der Importer sucht der Reihe nach nach existierenden Feldern.

Optional später:

```text
note-type-spezifische Mapper
```

Beispiel:

```yaml
note_types:
  Chinese Vocabulary:
    word: Hanzi
    meaning: German
    pinyin: Pinyin

  HSK:
    word: Simplified
    meaning: Meaning
```

---

# 31. Anki Datenmodell

Zusätzlich zu `anki_vocabulary` sollen die nativen Anki-Objekte teilweise erhalten bleiben.

## anki_notes

```text
note_id
model_name
deck_name
tags_json
fields_json
modified_at
synced_at
```

## anki_cards

```text
card_id
note_id
deck_name
queue
type
due
interval_days
ease_factor
reps
lapses
left
odue
odid
modified_at
synced_at
```

## anki_reviews

Optional für detailliertere Progress-Berechnung:

```text
review_id
card_id
reviewed_at
ease
interval
last_interval
factor
review_duration_ms
review_type
```

## anki_word_links

Verknüpft Anki-Objekte mit normalisierten Vocabulary-Einträgen:

```text
word_id
note_id
card_id
mapping_confidence
is_primary
```

Dadurch kann ein Wort mit mehreren Karten verbunden sein.

---

# 32. Scheduling- und Progress-Informationen

Die Anwendung soll Scheduling-Daten nicht nur importieren, sondern semantisch nutzbar machen.

Mindestens folgende Informationen sollen berücksichtigt werden:

```text
due
interval
reps
lapses
ease/factor
queue
card type
last review
next due date
maturity
```

Daraus sollen normalisierte Lernmetriken erzeugt werden.

Empfohlen:

```text
familiarity_score
retrievability_score
stability_score
difficulty_score
review_priority
is_due
is_overdue
days_until_due
```

Nicht alle Werte müssen im MVP wissenschaftlich perfekt sein.

Wichtig ist eine saubere Trennung zwischen:

```text
raw Anki state
```

und:

```text
derived learning metrics
```

---

# 33. Familiarity und Review Priority

Der bisherige `familiarity_score` bleibt bestehen.

Zusätzlich soll ein separater `review_priority` eingeführt werden.

Beispiel:

```text
familiarity_score
→ Wie gut kennt der Nutzer das Wort grundsätzlich?

review_priority
→ Wie sinnvoll wäre es, das Wort jetzt zu trainieren?
```

Beide Werte dürfen unterschiedlich sein.

Beispiel:

```text
Wort sehr gut gelernt
aber seit langer Zeit überfällig

familiarity = 0.90
review_priority = 0.88
```

oder:

```text
neues Wort
gerade erfolgreich gelernt
noch nicht wieder fällig

familiarity = 0.25
review_priority = 0.35
```

Sampling-Strategien sollen beide Werte verwenden können.

---

# 34. Scheduling-aware Sampling

`sample_vocabulary` soll um Scheduling-Parameter erweitert werden.

Beispiel:

```json
{
  "count": 8,
  "strategy": "reinforcement",
  "scheduling": {
    "prefer_due": true,
    "prefer_overdue": true,
    "max_new_words": 1
  }
}
```

Mögliche Strategien:

```text
comfort
challenge
balanced
due
overdue
reinforcement
weak_words
mature_words
```

## due

Priorisiert aktuell fällige Karten.

## overdue

Priorisiert überfällige Karten.

## weak_words

Hohe Lapse Rate / geringer Familiarity Score.

## mature_words

Gut bekannte Wörter als stabiler Satzkontext.

## reinforcement

Kombiniert z. B.:

```text
1 Target Word mit hoher Review Priority
+
3-5 gut bekannte Kontextwörter
```

Diese Strategie soll der Standard für Satzgenerierung sein.

---

# 35. Anki Sync Service

Ein eigener Service soll die Synchronisation kapseln.

```text
AnkiSyncService
```

Verantwortung:

```text
connectivity check
deck discovery
incremental import
note/card upserts
deleted item handling
progress recalculation
word mapping
sync metadata
```

Beispiel API:

```python
sync_service.sync_all()
sync_service.sync_deck("Chinese")
sync_service.sync_note_ids([...])
sync_service.refresh_progress()
```

---

# 36. Incremental Sync

Nach dem Initialimport sollen möglichst nur Änderungen synchronisiert werden.

Dazu speichern:

```text
last_successful_sync
last_full_sync
anki_modified_timestamp
```

Wenn die verwendete Anki-Schnittstelle Änderungszeitpunkte zuverlässig liefert:

```text
nur geänderte Notes/Cards abrufen
```

Falls nicht zuverlässig möglich:

```text
regelmäßiger Full Metadata Sync
+
lokale Upserts
```

Für den MVP ist Korrektheit wichtiger als maximale Optimierung.

---

# 37. Deleted Cards / Notes

Der Importer muss damit umgehen, dass Karten oder Notes in Anki gelöscht wurden.

Nicht sofort hart löschen.

Empfohlen:

```text
is_active = false
deleted_from_anki_at = timestamp
```

Dadurch bleiben Historie und bereits generierte Beispielsätze nachvollziehbar.

---

# 38. Import Status und Observability

Da zunächst kein Frontend existiert, müssen CLI und Logs ausreichend Information liefern.

Beispiel:

```text
Connected to Anki at http://127.0.0.1:8765

Decks found: 4
Selected deck: Chinese

Notes scanned: 2841
Cards scanned: 4128

Vocabulary items:
  new: 43
  updated: 119
  unchanged: 2679
  mapping errors: 7

OpenHowNet matches:
  high confidence: 2530
  ambiguous: 81
  unmatched: 230

SUBTLEX matches:
  matched: 2712
  unmatched: 129
```

Logging soll strukturiert sein und später leicht in JSON umgestellt werden können.

---

# 39. Anki MCP Tools

Zusätzlich zu den bisherigen Vocabulary Tools sollen dedizierte Anki Tools bereitgestellt werden.

## 39.1 anki_status

Zweck:

Verbindung und Sync-Zustand prüfen.

Output Beispiel:

```json
{
  "connected": true,
  "provider": "ankiconnect",
  "last_sync": "2026-09-11T18:42:00Z",
  "decks": ["Chinese", "Chinese Sentences"]
}
```

## 39.2 anki_sync

Zweck:

Anki-Daten aktiv aktualisieren.

Input:

```json
{
  "deck": "Chinese",
  "mode": "incremental"
}
```

Modes:

```text
incremental
full
progress_only
```

Output:

```json
{
  "notes_updated": 51,
  "cards_updated": 76,
  "words_updated": 49,
  "errors": []
}
```

## 39.3 get_learning_state

Zweck:

Lernstatus für Wörter abfragen.

Input:

```json
{
  "words": ["比赛", "参加", "学校"]
}
```

Output:

```json
{
  "比赛": {
    "familiarity": 0.82,
    "review_priority": 0.71,
    "is_due": true,
    "interval_days": 19,
    "reps": 12,
    "lapses": 1
  }
}
```

## 39.4 get_due_vocabulary

Zweck:

Fällige Vokabeln als Lernziele abrufen.

Input:

```json
{
  "deck": "Chinese",
  "limit": 20,
  "include_overdue": true
}
```

Output:

```json
{
  "words": [
    {
      "word": "感冒",
      "review_priority": 0.94,
      "familiarity": 0.58
    }
  ]
}
```

---

# 40. MCP Tool Set nach Erweiterung

Empfohlenes vollständiges MVP-Toolset:

```text
Anki / Sync
-----------
anki_status
anki_sync
get_learning_state
get_due_vocabulary

Vocabulary / Semantics
----------------------
sample_vocabulary
inspect_vocabulary
find_related_vocabulary
find_compatible_vocabulary
evaluate_word_set

Persistence
-----------
record_generated_example
```

Optional später:

```text
mark_example_feedback
record_user_error
search_examples
```

---

# 41. Backend-only Scope

Für die erste Version wird ausdrücklich KEIN Frontend benötigt.

Nicht bauen:

```text
React
Vue
Svelte
Electron UI
Web Dashboard
Auth UI
User Management
Browser-based Deck Editor
```

Der MVP besteht aus:

```text
Python package
+
SQLite
+
Anki integration
+
OpenHowNet
+
SUBTLEX-CH
+
MCP server
+
CLI/debug commands
+
tests
```

Interaktion erfolgt zunächst ausschließlich über:

```text
MCP Client
oder
CLI
oder
automatisierte Tests
```

---

# 42. Projektstruktur

Empfohlene Struktur:

```text
project/
│
├── pyproject.toml
├── README.md
├── .env.example
│
├── src/
│   └── sprachapp_mcp/
│       │
│       ├── config/
│       ├── db/
│       │   ├── models.py
│       │   ├── migrations/
│       │   └── repository.py
│       │
│       ├── anki/
│       │   ├── provider.py
│       │   ├── ankiconnect.py
│       │   ├── importer.py
│       │   ├── sync.py
│       │   ├── mapping.py
│       │   └── scoring.py
│       │
│       ├── subtlex/
│       │   ├── importer.py
│       │   └── service.py
│       │
│       ├── hownet/
│       │   ├── importer.py
│       │   ├── service.py
│       │   ├── senses.py
│       │   └── semantics.py
│       │
│       ├── vocabulary/
│       │   ├── service.py
│       │   ├── sampling.py
│       │   ├── ranking.py
│       │   ├── compatibility.py
│       │   └── evaluation.py
│       │
│       ├── examples/
│       │   └── service.py
│       │
│       ├── mcp/
│       │   ├── server.py
│       │   └── tools/
│       │
│       └── cli.py
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
│
└── data/
    ├── subtlex/
    ├── hownet/
    └── app.db
```

---

# 43. CLI für Entwicklung und Betrieb

Da kein Frontend existiert, soll eine kleine CLI mitgeliefert werden.

Beispiele:

```bash
sprachapp anki status
sprachapp anki decks
sprachapp anki sync
sprachapp anki sync --deck Chinese
sprachapp anki sync --full

sprachapp vocab inspect 比赛
sprachapp vocab sample --strategy reinforcement --count 8

sprachapp hownet inspect 苹果
sprachapp subtlex inspect 参加

sprachapp db stats
sprachapp mcp serve
```

Diese CLI dient primär:

```text
Debugging
Import
Administration
Tests
lokaler Betrieb
```

---

# 44. Initial Setup Workflow

Ein neuer Nutzer bzw. eine frische Installation soll ungefähr diesen Ablauf haben:

```text
1. Dependencies installieren
2. OpenHowNet-Daten herunterladen
3. SUBTLEX-CH importieren
4. Anki-Verbindung konfigurieren
5. Verbindung prüfen
6. gewünschten Deck-Filter setzen
7. Full Anki Import durchführen
8. Word Normalization
9. OpenHowNet Sense Matching
10. SUBTLEX Merge
11. Familiarity / Review Priority berechnen
12. MCP Server starten
```

CLI-Beispiel:

```bash
sprachapp setup hownet
sprachapp setup subtlex ./data/SUBTLEX-CH.txt
sprachapp anki status
sprachapp anki sync --full
sprachapp db stats
sprachapp mcp serve
```

---

# 45. Fehlerfälle

Der neue MCP muss robuste Fehlerbehandlung besitzen.

## Anki nicht erreichbar

```json
{
  "error": "ANKI_UNAVAILABLE",
  "message": "Could not connect to configured Anki provider."
}
```

Vocabulary-Abfragen gegen bereits synchronisierte lokale Daten sollen trotzdem weiter funktionieren.

## Wort nicht in OpenHowNet

Kein harter Fehler.

```json
{
  "hownet": null,
  "semantic_confidence": 0.0
}
```

## Wort nicht in SUBTLEX

Kein harter Fehler.

```json
{
  "frequency": null
}
```

## Mehrdeutiger Sense

```json
{
  "sense_status": "ambiguous",
  "candidate_senses": []
}
```

Der Agent kann trotzdem mit reduzierter Confidence weiterarbeiten.

---

# 46. Offline-first Verhalten

Die lokale DB ist die Runtime Source of Truth für MCP-Abfragen.

Anki wird nicht bei jeder Anfrage live abgefragt.

Stattdessen:

```text
Anki
  ↓ sync
Local DB
  ↓
MCP runtime
```

Vorteile:

```text
schnell
reproduzierbar
robust wenn Anki geschlossen ist
weniger API Calls
einfachere Tests
```

Nur explizite Sync-Tools greifen aktiv auf Anki zu.

---

# 47. Teststrategie für Anki

Unit Tests dürfen keinen laufenden Anki-Server benötigen.

Daher:

```text
AnkiProvider Interface
        ↓
FakeAnkiProvider
```

Integration Tests können optional gegen AnkiConnect laufen.

Zu testen:

```text
Initialimport
idempotenter Re-Import
Card Update
Note Update
Deck Filter
Deleted Cards
mehrere Cards pro Note
mehrere Cards pro Wort
fehlende Felder
abweichende Note Types
Scheduling Updates
Familiarity Recalculation
Review Priority Recalculation
Anki offline
```

---

# 48. Erweiterte Definition of Done

Der komplette MCP-Neubau gilt als MVP-fertig, wenn folgende Schritte funktionieren:

```text
1. Anki Desktop / Anki Server ist erreichbar.
2. Der MCP kann den Verbindungsstatus prüfen.
3. Ein konfiguriertes Deck kann vollständig importiert werden.
4. Notes und Cards werden lokal gespeichert.
5. Scheduling- und Progress-Daten werden importiert.
6. Familiarity und Review Priority werden berechnet.
7. SUBTLEX-CH Daten werden lokal gemerged.
8. OpenHowNet Senses und Semantik werden lokal gemerged.
9. Ein Wort kann vollständig inspiziert werden.
10. Due/Overdue Wörter können abgefragt werden.
11. Initiale Lernwörter können nach Strategie gesampelt werden.
12. Der Agent kann semantisch verwandte Wörter suchen.
13. Der Agent kann semantisch kompatible Wörter suchen.
14. Der Agent kann ein Wortset evaluieren.
15. Mehrere MCP Calls können hintereinander erfolgen.
16. Generierte Beispielsätze können gespeichert werden.
17. Alle Runtime-Abfragen funktionieren nach Sync auch ohne laufendes Anki.
18. Es existiert kein Frontend-Zwang.
```

---

# 49. Priorisierte Implementierungsreihenfolge für den kompletten Neubau

## Milestone 1 — Foundation

- [ ] Python-Projekt initialisieren
- [ ] Config-System
- [ ] SQLite + Migrationen
- [ ] Repository Layer
- [ ] Logging
- [ ] Test Setup

## Milestone 2 — Anki Integration

- [ ] `AnkiProvider` Interface
- [ ] AnkiConnect Adapter
- [ ] Connection Status
- [ ] Deck Discovery
- [ ] Note Import
- [ ] Card Import
- [ ] Scheduling Import
- [ ] konfigurierbares Field Mapping
- [ ] idempotente Upserts
- [ ] Deleted-item Handling
- [ ] Sync Metadata

## Milestone 3 — Learning Model

- [ ] Raw Scheduling Model
- [ ] Familiarity Score
- [ ] Review Priority
- [ ] Due/Overdue Detection
- [ ] Sampling nach Lernzustand

## Milestone 4 — SUBTLEX

- [ ] Parser
- [ ] Import
- [ ] Word Matching
- [ ] Frequency Percentiles
- [ ] POS Distribution

## Milestone 5 — OpenHowNet

- [ ] lokale Datenintegration
- [ ] Sense Import
- [ ] Sememe Import
- [ ] Relation Import
- [ ] Word/Sense Mapping
- [ ] Semantic Neighbors
- [ ] Compatibility Heuristics

## Milestone 6 — Unified Vocabulary Engine

- [ ] `VocabularyEntry`
- [ ] inspect
- [ ] sample
- [ ] related
- [ ] compatible
- [ ] evaluate
- [ ] generated example persistence

## Milestone 7 — MCP

- [ ] MCP Server
- [ ] `anki_status`
- [ ] `anki_sync`
- [ ] `get_learning_state`
- [ ] `get_due_vocabulary`
- [ ] `sample_vocabulary`
- [ ] `inspect_vocabulary`
- [ ] `find_related_vocabulary`
- [ ] `find_compatible_vocabulary`
- [ ] `evaluate_word_set`
- [ ] `record_generated_example`

## Milestone 8 — End-to-End

- [ ] Full Import Test
- [ ] Incremental Sync Test
- [ ] Agent Tool Loop Test
- [ ] Offline Runtime Test
- [ ] Satzgenerierungs-Demo
- [ ] README für lokalen Betrieb
