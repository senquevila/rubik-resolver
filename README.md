# Rubik Resolver

Cubo de Rubik 3D que resuelve tu cubo paso a paso y explica cada movimiento.
Pintas los colores de tu cubo real en el cubo desenrollado y la app reproduce
la solución por el método principiante (capa por capa).

![Constructor](docs/constructor.png)

## Requisitos

- Python 3.12
- [uv](https://docs.astral.sh/uv/)

## Uso

```sh
uv run rubik-resolver
```

### Pestaña Constructor

1. Sostén tu cubo con **amarillo arriba y verde al frente**.
2. El cubo empieza lleno (cada color 9/9). Elige un color en la paleta y haz clic
   (o arrastra) sobre las casillas del cubo desenrollado. Pintar es un intercambio:
   si pintas de blanco una casilla amarilla, una casilla blanca pasa a amarilla,
   así que cada color siempre queda en 9. Las casillas que ya pintaste no se mueven.
3. Botones: **Reset** (cubo resuelto), **Scramble** (mezcla al azar),
   **Check** (dice si el cubo es real y, si no, por qué, con una X en las piezas imposibles o repetidas), **Save** / **Open** (guardar o abrir un `.txt`).
4. Con **<** / **>** cambias qué cara lateral queda en el centro de la cruz; Top y Bottom giran
   para seguir tocándola. Solo cambia el dibujo, no el cubo.

### Pestaña Resolver

Pulsa **Solve**. Cada movimiento se muestra con su razón; en el cubo,
cada casilla de color que se mueve sigue un camino con su propia letra: **A1** marca dónde está y **A2**
a dónde va. Los demás caminos siguen con **B1**/**B2**, **C1**/**C2**... (una arista son dos caminos,
una esquina tres). Cada camino tiene su color (A celeste, B rosa, C verde lima...), con borde negro
para que se vea sobre cualquier casilla.

| Tecla | Acción |
|-------|--------|
| `U D L R F B` | Girar una cara (Shift: al revés) |
| Espacio | Pausa / continuar |
| Flechas | Paso atrás / adelante |
| `1` / `2` | Girar la cámara hacia las piezas (1) o sus destinos (2) |
| Arrastrar / rueda | Rotar la vista / zoom |

Etapas de la solución: cruz blanca, esquinas blancas, aristas de la capa media,
cruz amarilla, alinear aristas amarillas, posicionar y orientar esquinas amarillas.

## Formato de archivo

Una línea por cara (`U R F D L B`), 9 casillas leídas de izquierda a derecha y de
arriba abajo. Cada letra es la cara cuyo centro tiene ese color; `.` es sin pintar.

```
U ....U....
R ....R....
F ....F....
D ....D....
L ....L....
B ....B....
```

## Estructura

- `src/rubik_resolver/cube.py`: modelo del cubo (54 casillas, giros, validación, archivo).
- `src/rubik_resolver/solver.py`: solucionador capa por capa con la razón de cada paso.
- `src/rubik_resolver/main.py`: interfaz 3D con [Ursina](https://www.ursinaengine.org/).

## Tests

```sh
uv run --with pytest python -m pytest
```
