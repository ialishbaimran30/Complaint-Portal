# Internal route evaluation

57 synthetic examples: 48 previously frozen four-class examples mapped to two routes, plus 9 required contextual projector examples (3/language). No operational labels or private data. Projector cases are specification checks, not held-out generalization evidence.

Model policy: `MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli@0a71e92a985b6e1ad1828cf67ce9c459639c1dca;context-v2`

Required projector cases passed: True

| Language | Size | Urgent recall | Standard recall | Macro F1 |
|---|---:|---:|---:|---:|
| all | 57 | 0.963 | 0.200 | 0.500 |
| en | 19 | 1.000 | 0.200 | 0.513 |
| ur | 19 | 0.889 | 0.200 | 0.474 |
| roman_ur | 19 | 1.000 | 0.200 | 0.513 |

## all

Confusion matrix: actual rows and predicted columns STANDARD, URGENT.

```
[6, 24]
[1, 26]
```

Urgent false negatives:
- لیب کے تمام کمپیوٹر خراب ہیں اور دو دن سے عملی کلاسیں بند ہیں۔

## en

Confusion matrix: actual rows and predicted columns STANDARD, URGENT.

```
[2, 8]
[0, 9]
```

Urgent false negatives:
- None in this synthetic sample.

## ur

Confusion matrix: actual rows and predicted columns STANDARD, URGENT.

```
[2, 8]
[1, 8]
```

Urgent false negatives:
- لیب کے تمام کمپیوٹر خراب ہیں اور دو دن سے عملی کلاسیں بند ہیں۔

## roman_ur

Confusion matrix: actual rows and predicted columns STANDARD, URGENT.

```
[2, 8]
[0, 9]
```

Urgent false negatives:
- None in this synthetic sample.
