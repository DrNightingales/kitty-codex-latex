# A quick test of the reader

Press `f` to jump to the fraction. Press Enter to copy its LaTeX.
The image path below is deliberately missing. The reader uses the alt text.

![$$\frac{1}{2}+\frac{1}{3}=\frac{5}{6}$$](/missing.png)

## Check the result in Python

Press `x` to jump to the code, then Enter to copy the whole block.
Try `Shift+V`, `j`, `j`, `y` to copy the first three lines, including a blank line.

```python
from fractions import Fraction

total = Fraction(1, 2) + Fraction(1, 3)
print(total)
```

Press `?` for help or `q` to close the reader.
