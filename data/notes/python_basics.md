# Lecture 1: Python Basics

These notes cover the building blocks used in every Python program: variables, data types, collections, control flow and functions.

## Variables and data types

A variable is a name that refers to a value stored in memory. In Python a variable is created the moment a value is assigned to it with the `=` operator, and no type declaration is needed. This is called dynamic typing: the type belongs to the value, not to the name, so the same name can later be bound to a value of a different type.

The four basic data types are:

- An integer is a whole number without a fractional part, such as `7` or `-12`. Its type is `int`.
- A float is a number with a decimal point, such as `3.14`. Its type is `float`.
- A string is a sequence of characters written between quotes, such as `"hello"`. Its type is `str`.
- A boolean is a value that is either `True` or `False`. Its type is `bool`.

The built-in function `type()` returns the type of a value. Dividing two integers with `/` always gives a float, while `//` performs floor division and drops the fractional part. For example, `7 / 2` is `3.5` but `7 // 2` is `3`. The `%` operator gives the remainder, so `7 % 2` is `1`.

Strings are immutable, which means their characters cannot be changed after the string is created. Any operation that seems to modify a string actually builds a new one.

## Lists, tuples and dictionaries

A list is an ordered, mutable collection written with square brackets. Items can be added with `append()`, removed with `remove()`, and reached by position. Indexing starts at 0, so the first item of `names` is `names[0]`, and the index `-1` refers to the last item.

A tuple is an ordered collection that cannot be changed after it is created. Tuples are written with parentheses and are often used for values that belong together, such as a pair of coordinates.

A dictionary is a collection of key-value pairs written with curly braces. Each key must be unique and immutable, so strings, numbers and tuples can be keys but lists cannot. Looking up a missing key with square brackets raises a `KeyError`, while the `get()` method returns `None` instead.

Slicing is the operation that takes part of a sequence using the form `start:stop`. The item at `start` is included and the item at `stop` is excluded, so `numbers[1:4]` returns the items at positions 1, 2 and 3.

```python
# Lists are mutable, tuples are not
scores = [70, 85, 90]
scores.append(100)
point = (3, 4)
```

## Conditions and loops

A condition is an expression that evaluates to `True` or `False`. The `if` statement runs a block only when its condition is true; `elif` checks a further condition, and `else` runs when none of the earlier conditions were true. Python uses indentation, not braces, to mark which lines belong to a block, and the standard indentation is four spaces.

A for loop is a statement that repeats a block once for each item of a sequence. The function `range(n)` produces the numbers from 0 up to but not including `n`, so `range(5)` gives 0, 1, 2, 3 and 4.

A while loop is a statement that repeats a block for as long as its condition stays true. If the condition never becomes false the loop never ends, which is called an infinite loop.

Inside a loop, `break` stops the loop immediately, and `continue` skips the rest of the current pass and moves on to the next one.

## Functions

A function is a named block of code that runs only when it is called. Functions are defined with the `def` keyword, followed by the function name, parentheses and a colon.

A parameter is a name listed in the function definition. An argument is the actual value passed to the function when it is called. A parameter can be given a default value, which is used when the caller does not pass that argument.

The `return` statement sends a value back to the caller and ends the function. A function without a `return` statement returns `None`.

A local variable is a variable created inside a function, and it exists only while that function is running. A global variable is a variable created outside every function, and it can be read from anywhere in the file.

```python
def area(width, height=1):
    return width * height

area(3)      # 3, height uses its default
area(3, 4)   # 12
```
