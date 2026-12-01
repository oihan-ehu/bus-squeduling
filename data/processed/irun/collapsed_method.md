# Collapsed stop matrix

Collapsed 78 stops into 41 representative stops using a 250 m complete-link geographic threshold. Every pair of source stops inside a cluster is within the threshold; proximity chains cannot expand a cluster beyond it.

Each collapsed node is represented by the member stop minimizing the sum of geographic distances to the other members (a medoid). Matrix entries use the original road costs between medoids. The expected-time and distance matrices are symmetrized by averaging the two directions when both exist, or using the available direction when only one exists.

Cluster sizes: 4, 4, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1. The expected-time matrix has 0 blank cells after symmetrization.
