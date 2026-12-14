"""Figure families, their examples, and the code checks every figure goes through.

* ``catalog``: the families and the examples a slot starts from, by level;
* ``example_ir``: the figure descriptions of the hard examples drawn from a description;
* ``levels``: how much construction each level needs, per family and grade;
* ``complexity``: what a figure contains (steps, element kinds), per family;
* ``measure``: coordinates of the named points of a figure, to check a keyed answer.

The pipeline only calls these modules; a new family or grade is data here.
"""
