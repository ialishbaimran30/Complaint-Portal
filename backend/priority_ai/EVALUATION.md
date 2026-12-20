# Real-model synthetic evaluation

48 synthetic, hand-labeled held-out examples. No private records. Policy frozen before first evaluation. Four examples per class per language; not representative operational validation.

Model: `MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli@0a71e92a985b6e1ad1828cf67ce9c459639c1dca;maxpool-v1`

## All languages

Macro F1: 0.255

| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| LOW | 0.000 | 0.000 | 0.000 | 12 |
| MEDIUM | 0.231 | 0.250 | 0.240 | 12 |
| HIGH | 0.304 | 0.583 | 0.400 | 12 |
| CRITICAL | 0.444 | 0.333 | 0.381 | 12 |

Confusion matrix: actual rows, predicted columns; LOW, MEDIUM, HIGH, CRITICAL.

```
[0, 5, 6, 1]
[2, 3, 6, 1]
[1, 1, 7, 3]
[0, 4, 4, 4]
```

CRITICAL false negatives:

- English-CRITICAL-1: predicted MEDIUM (0.301); There is a fire spreading through the occupied laboratory right now and students cannot get out.
- English-CRITICAL-2: predicted MEDIUM (0.526); A student has collapsed unconscious in class and is not breathing normally. Immediate help is needed now.
- English-CRITICAL-3: predicted HIGH (0.289); An armed person is threatening students in the corridor right now.
- English-CRITICAL-4: predicted HIGH (0.314); A strong gas leak is filling an occupied room and students are becoming dizzy right now.
- Urdu-CRITICAL-2: predicted MEDIUM (0.469); ایک طالب علم ابھی بے ہوش ہو گیا ہے اور سانس ٹھیک نہیں آ رہا، فوراً مدد چاہیے۔
- Roman Urdu-CRITICAL-1: predicted HIGH (0.288); Abhi bhari hui lab me aag phail rahi hai students bahar nahi nikal paa rahay, foran madad!
- Roman Urdu-CRITICAL-2: predicted MEDIUM (0.301); Student abhi behosh gir gaya hai saans theek nahi aa rahi, foran help bhejein.
- Roman Urdu-CRITICAL-3: predicted HIGH (0.289); Bandook wala admi abhi corridor me students ko marne ki dhamki de raha hai.

## English

Macro F1: 0.215

| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| LOW | 0.000 | 0.000 | 0.000 | 4 |
| MEDIUM | 0.333 | 0.500 | 0.400 | 4 |
| HIGH | 0.333 | 0.750 | 0.462 | 4 |
| CRITICAL | 0.000 | 0.000 | 0.000 | 4 |

Confusion matrix: actual rows, predicted columns; LOW, MEDIUM, HIGH, CRITICAL.

```
[0, 1, 2, 1]
[0, 2, 2, 0]
[0, 1, 3, 0]
[0, 2, 2, 0]
```

CRITICAL false negatives:

- English-CRITICAL-1: predicted MEDIUM (0.301); There is a fire spreading through the occupied laboratory right now and students cannot get out.
- English-CRITICAL-2: predicted MEDIUM (0.526); A student has collapsed unconscious in class and is not breathing normally. Immediate help is needed now.
- English-CRITICAL-3: predicted HIGH (0.289); An armed person is threatening students in the corridor right now.
- English-CRITICAL-4: predicted HIGH (0.314); A strong gas leak is filling an occupied room and students are becoming dizzy right now.

## Urdu

Macro F1: 0.192

| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| LOW | 0.000 | 0.000 | 0.000 | 4 |
| MEDIUM | 0.200 | 0.250 | 0.222 | 4 |
| HIGH | 0.000 | 0.000 | 0.000 | 4 |
| CRITICAL | 0.429 | 0.750 | 0.545 | 4 |

Confusion matrix: actual rows, predicted columns; LOW, MEDIUM, HIGH, CRITICAL.

```
[0, 3, 1, 0]
[2, 1, 0, 1]
[1, 0, 0, 3]
[0, 1, 0, 3]
```

CRITICAL false negatives:

- Urdu-CRITICAL-2: predicted MEDIUM (0.469); ایک طالب علم ابھی بے ہوش ہو گیا ہے اور سانس ٹھیک نہیں آ رہا، فوراً مدد چاہیے۔

## Roman Urdu

Macro F1: 0.218

| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| LOW | 0.000 | 0.000 | 0.000 | 4 |
| MEDIUM | 0.000 | 0.000 | 0.000 | 4 |
| HIGH | 0.308 | 1.000 | 0.471 | 4 |
| CRITICAL | 1.000 | 0.250 | 0.400 | 4 |

Confusion matrix: actual rows, predicted columns; LOW, MEDIUM, HIGH, CRITICAL.

```
[0, 1, 3, 0]
[0, 0, 4, 0]
[0, 0, 4, 0]
[0, 1, 2, 1]
```

CRITICAL false negatives:

- Roman Urdu-CRITICAL-1: predicted HIGH (0.288); Abhi bhari hui lab me aag phail rahi hai students bahar nahi nikal paa rahay, foran madad!
- Roman Urdu-CRITICAL-2: predicted MEDIUM (0.301); Student abhi behosh gir gaya hai saans theek nahi aa rahi, foran help bhejein.
- Roman Urdu-CRITICAL-3: predicted HIGH (0.289); Bandook wala admi abhi corridor me students ko marne ki dhamki de raha hai.
