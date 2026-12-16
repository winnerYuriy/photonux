/*
 * Медіана з ковзною гістограмою (256 рівнів) для фільтрів «Медіана» і
 * «Пил і подряпини» (photonux/core/filters.py).
 *
 * Зображення ділиться на вертикальні смуги; кожну смугу Python рахує в
 * окремому потоці (GIL під час обчислення відпущено). У смузі для кожного
 * стовпця тримається гістограма його вертикального відрізка висотою 2r+1
 * («смужка» стовпця). Під час переходу на наступний рядок кожна смужка
 * змінюється лише на два пікселі (один виходить, один входить), а під час
 * зсуву вікна праворуч гістограма вікна змінюється на одну смужку. Тому
 * ціна пікселя майже не залежить від радіуса, на відміну від (2r+1)² вибірок.
 *
 * Для малих радіусів дешевше оновлювати гістограму вікна попіксельно
 * (2·(2r+1) змін замість 256), тож там смужки не потрібні.
 *
 * Семантика та сама, що й у numpy-версії: за межами зображення — крайні
 * пікселі (np.pad mode="edge"), медіана — елемент із номером (2r+1)²//2
 * у впорядкованому вікні; кожен канал окремо.
 */

#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define BINS 256
#define COARSE 16

/* До цього радіуса гістограма вікна оновлюється попіксельно */
#ifndef DIRECT_RADIUS
#define DIRECT_RADIUS 8
#endif

static inline Py_ssize_t clampi(Py_ssize_t i, Py_ssize_t n)
{
    return i < 0 ? 0 : (i >= n ? n - 1 : i);
}

static inline uint8_t pick(const uint32_t *hist, const uint32_t *coarse, uint32_t target)
{
    uint32_t seen = 0;
    int b = 0;
    while (b < COARSE - 1 && seen + coarse[b] <= target) {
        seen += coarse[b];
        b++;
    }
    int v = b * COARSE;
    int end = v + COARSE;
    for (; v < end - 1; v++) {
        seen += hist[v];
        if (seen > target)
            break;
    }
    return (uint8_t)v;
}

/* Попіксельне оновлення: малі радіуси */
static void strip_direct(const uint8_t *src, uint8_t *dst, Py_ssize_t h, Py_ssize_t w,
                         int ch, int c, int r, Py_ssize_t x0, Py_ssize_t x1)
{
    const Py_ssize_t row = w * ch;
    const uint32_t target = (uint32_t)((2 * r + 1) * (2 * r + 1) / 2);
    uint32_t hist[BINS], coarse[COARSE];

    for (Py_ssize_t y = 0; y < h; y++) {
        memset(hist, 0, sizeof hist);
        memset(coarse, 0, sizeof coarse);
        for (int ky = -r; ky <= r; ky++) {
            const uint8_t *line = src + clampi(y + ky, h) * row + c;
            for (int kx = -r; kx <= r; kx++) {
                uint8_t v = line[clampi(x0 + kx, w) * ch];
                hist[v]++;
                coarse[v >> 4]++;
            }
        }
        uint8_t *out = dst + y * row + c;
        for (Py_ssize_t x = x0; x < x1; x++) {
            out[x * ch] = pick(hist, coarse, target);
            if (x + 1 == x1)
                break;
            Py_ssize_t leave = clampi(x - r, w), enter = clampi(x + r + 1, w);
            if (leave == enter)
                continue;
            for (int ky = -r; ky <= r; ky++) {
                const uint8_t *line = src + clampi(y + ky, h) * row + c;
                uint8_t a = line[leave * ch], b = line[enter * ch];
                hist[a]--;
                coarse[a >> 4]--;
                hist[b]++;
                coarse[b >> 4]++;
            }
        }
    }
}

/* Скільки з 2r+1 стовпців вікна з центром center припадає на стовпець col */
static inline uint32_t multiplicity(Py_ssize_t col, Py_ssize_t center, Py_ssize_t w, int r)
{
    uint32_t m = 0;
    for (Py_ssize_t k = -r; k <= r; k++)
        m += clampi(center + k, w) == col;
    return m;
}

/* Смужки стовпців: великі радіуси */
static int strip_bands(const uint8_t *src, uint8_t *dst, Py_ssize_t h, Py_ssize_t w,
                       int ch, int c, int r, Py_ssize_t x0, Py_ssize_t x1)
{
    const Py_ssize_t row = w * ch;
    const uint32_t target = (uint32_t)((2 * r + 1) * (2 * r + 1) / 2);
    const Py_ssize_t lo = clampi(x0 - r, w), hi = clampi(x1 - 1 + r, w) + 1;
    const Py_ssize_t n = hi - lo;

    uint16_t *bands = calloc((size_t)n * BINS, sizeof *bands);
    uint16_t *cbands = calloc((size_t)n * COARSE, sizeof *cbands);
    uint32_t *mult = calloc((size_t)n, sizeof *mult);
    if (!bands || !cbands || !mult) {
        free(bands);
        free(cbands);
        free(mult);
        return -1;
    }
    /* Смужки першого рядка: рядки -r..r (за краєм — крайній рядок) */
    for (int ky = -r; ky <= r; ky++) {
        const uint8_t *line = src + clampi(ky, h) * row + c;
        for (Py_ssize_t i = 0; i < n; i++) {
            uint8_t v = line[(lo + i) * ch];
            bands[i * BINS + v]++;
            cbands[i * COARSE + (v >> 4)]++;
        }
    }
    /* Гістограма вікна біля x0: сума смужок з урахуванням крайніх стовпців */
    uint32_t first[BINS] = {0}, cfirst[COARSE] = {0};
    for (Py_ssize_t i = 0; i < n; i++) {
        mult[i] = multiplicity(lo + i, x0, w, r);
        if (!mult[i])
            continue;
        for (int v = 0; v < BINS; v++)
            first[v] += mult[i] * bands[i * BINS + v];
        for (int b = 0; b < COARSE; b++)
            cfirst[b] += mult[i] * cbands[i * COARSE + b];
    }

    uint32_t hist[BINS], coarse[COARSE];
    for (Py_ssize_t y = 0; y < h; y++) {
        memcpy(hist, first, sizeof hist);
        memcpy(coarse, cfirst, sizeof coarse);
        uint8_t *out = dst + y * row + c;
        for (Py_ssize_t x = x0; x < x1; x++) {
            out[x * ch] = pick(hist, coarse, target);
            if (x + 1 == x1)
                break;
            Py_ssize_t leave = clampi(x - r, w) - lo, enter = clampi(x + r + 1, w) - lo;
            if (leave == enter)
                continue;
            const uint16_t *a = bands + leave * BINS, *b = bands + enter * BINS;
            for (int v = 0; v < BINS; v++)
                hist[v] += (uint32_t)b[v] - (uint32_t)a[v];
            const uint16_t *ca = cbands + leave * COARSE, *cb = cbands + enter * COARSE;
            for (int k = 0; k < COARSE; k++)
                coarse[k] += (uint32_t)cb[k] - (uint32_t)ca[k];
        }
        if (y + 1 == h)
            break;
        /* Наступний рядок: у кожній смужці один піксель виходить, один входить */
        const uint8_t *gone = src + clampi(y - r, h) * row + c;
        const uint8_t *come = src + clampi(y + r + 1, h) * row + c;
        for (Py_ssize_t i = 0; i < n; i++) {
            uint8_t a = gone[(lo + i) * ch], b = come[(lo + i) * ch];
            if (a == b)
                continue;
            bands[i * BINS + a]--;
            bands[i * BINS + b]++;
            cbands[i * COARSE + (a >> 4)]--;
            cbands[i * COARSE + (b >> 4)]++;
            first[a] -= mult[i];
            first[b] += mult[i];
            cfirst[a >> 4] -= mult[i];
            cfirst[b >> 4] += mult[i];
        }
    }
    free(bands);
    free(cbands);
    free(mult);
    return 0;
}

PyDoc_STRVAR(median_strip_doc,
"median_strip(src, dst, height, width, channels, radius, x0, x1)\n\n"
"Медіана стовпців x0..x1 (без x1) зображення uint8 «висота × ширина × канали»\n"
"(src і dst — суцільні буфери однакового розміру). Пише лише ці стовпці dst.");

static PyObject *median_strip(PyObject *self, PyObject *args)
{
    Py_buffer src, dst;
    Py_ssize_t h, w, x0, x1;
    int ch, r;
    if (!PyArg_ParseTuple(args, "y*w*nniinn", &src, &dst, &h, &w, &ch, &r, &x0, &x1))
        return NULL;
    PyObject *result = NULL;
    if (h < 1 || w < 1 || ch < 1 || r < 1 || r > 30000 || x0 < 0 || x1 > w || x0 >= x1) {
        PyErr_SetString(PyExc_ValueError, "median_strip: неправильні розміри");
        goto done;
    }
    if (src.len != h * w * ch || dst.len != src.len) {
        PyErr_SetString(PyExc_ValueError, "median_strip: розмір буфера не збігається");
        goto done;
    }
    int failed = 0;
    Py_BEGIN_ALLOW_THREADS
    for (int c = 0; c < ch && !failed; c++) {
        if (r <= DIRECT_RADIUS)
            strip_direct(src.buf, dst.buf, h, w, ch, c, r, x0, x1);
        else
            failed = strip_bands(src.buf, dst.buf, h, w, ch, c, r, x0, x1);
    }
    Py_END_ALLOW_THREADS
    if (failed) {
        PyErr_NoMemory();
        goto done;
    }
    result = Py_NewRef(Py_None);
done:
    PyBuffer_Release(&src);
    PyBuffer_Release(&dst);
    return result;
}

static PyMethodDef methods[] = {
    {"median_strip", median_strip, METH_VARARGS, median_strip_doc},
    {NULL, NULL, 0, NULL},
};

static PyModuleDef_Slot slots[] = {
#ifdef Py_mod_gil
    {Py_mod_gil, Py_MOD_GIL_NOT_USED},
#endif
    {0, NULL},
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "_median", "Ковзна гістограма для медіани", 0, methods,
    slots, NULL, NULL, NULL,
};

PyMODINIT_FUNC PyInit__median(void)
{
    return PyModuleDef_Init(&module);
}
