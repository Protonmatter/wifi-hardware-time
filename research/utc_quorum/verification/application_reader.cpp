// B13.1, GIL-enabled CPython. The B12 Board remains the sole writer.
// Integer objects carry arbitrary-width signed epochs, offsets and rate terms.
// Machine words only carry checked counter coordinates and bounded charges.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <climits>
#include <memory>

namespace {
using Word = unsigned long long;
constexpr Word cap = 400000;

struct Failed {};
struct Drop {
    void operator()(PyObject *p) const noexcept { Py_DECREF(p); }
};
using Ref = std::unique_ptr<PyObject, Drop>;

Ref own(PyObject *p) {
    if (!p) throw Failed{};
    return Ref(p);
}

void require(bool ok, const char *why) {
    if (!ok) {
        PyErr_SetString(PyExc_ValueError, why);
        throw Failed{};
    }
}

// Cache attribute names per module. Never cache a board or its current state.
#define READER_KEYS(X) \
    X(lock) X(acquire) X(release) X(closed) X(current) X(domain) X(visible) \
    X(numerator) X(denominator) X(anchor) X(rate) X(radius) X(offset) X(pieces) \
    X(snapshot) X(state) X(expiry) X(value) X(status) X(publication) X(event) \
    X(tracking) X(holdover) X(busy) X(revoked) X(replaced) X(reversed) X(expired) X(ok)
struct Names {
#define FIELD(key) PyObject *key;
    READER_KEYS(FIELD)
#undef FIELD
};

Names &names(PyObject *m) {
    return *static_cast<Names *>(PyModule_GetState(m));
}

void free_names(void *module) {
    auto &k = names(static_cast<PyObject *>(module));
#define DROP(key) Py_XDECREF(k.key);
    READER_KEYS(DROP)
#undef DROP
}

Ref get(PyObject *p, PyObject *name) {
    return own(PyObject_GetAttr(p, name));
}

bool less(PyObject *a, PyObject *b) {
    const int result = PyObject_RichCompareBool(a, b, Py_LT);
    if (result < 0) throw Failed{};
    return result != 0;
}

bool number(PyObject *p, Word &value) {
    if (!PyLong_CheckExact(p)) return false;
    value = PyLong_AsUnsignedLongLong(p);
    if (!PyErr_Occurred()) return true;
    if (!PyErr_ExceptionMatches(PyExc_OverflowError)) throw Failed{};
    PyErr_Clear();
    return false;
}

Word checked(PyObject *p) {
    Word value = 0;
    require(number(p, value), "invalid unsigned nanoseconds");
    return value;
}

Ref integer(Word x) { return own(PyLong_FromUnsignedLongLong(x)); }

// Retain a strong reference under the existing lock. Never retry a busy read.
// Always release on a failed read. Preserve the original Python exception.
struct View {
    bool busy = false;
    bool closed = false;
    Ref publication, visible, domain;

    View(const Names &k, PyObject *board, bool for_lookup) {
        auto lock = get(board, k.lock);
        auto held = own(PyObject_CallMethodOneArg(lock.get(), k.acquire, Py_False));
        if (held.get() != Py_True) {
            busy = true;
            return;
        }
        try {
            closed = get(board, k.closed).get() != Py_False;
            if (!closed) {
                publication = get(board, k.current);
                if (for_lookup) {
                    domain = get(board, k.domain);
                    visible = get(board, k.visible);
                }
            }
        } catch (const Failed &) {
#if PY_VERSION_HEX >= 0x030C0000
            auto *exc = PyErr_GetRaisedException();
            Py_XDECREF(PyObject_CallMethodNoArgs(lock.get(), k.release));
            PyErr_SetRaisedException(exc);
#else
            PyObject *type, *value, *trace;
            PyErr_Fetch(&type, &value, &trace);
            Py_XDECREF(PyObject_CallMethodNoArgs(lock.get(), k.release));
            PyErr_Restore(type, value, trace);
#endif
            throw;
        }
        own(PyObject_CallMethodNoArgs(lock.get(), k.release));
    }
};

// Vectorcall passes the original Python constructor arguments directly.
template <typename... P>
PyObject *construct(PyObject *cls, P... fields) {
    PyObject *args[] = {fields...};
    return PyObject_Vectorcall(cls, args, sizeof...(fields), nullptr);
}

struct Motion {
    long long displacement;
    Word charge;
};

Motion motion(const Names &k, PyObject *rate, Word age) {
    auto n = get(rate, k.numerator);
    auto d = get(rate, k.denominator);
    int no = 0, de = 0;
    const auto top = PyLong_AsLongLongAndOverflow(n.get(), &no);
    const auto bottom = PyLong_AsLongLongAndOverflow(d.get(), &de);
    if (PyErr_Occurred()) throw Failed{};
    if (!no && !de && bottom > 0) {
        const Word num = top < 0 ? Word(0) - static_cast<Word>(top) : static_cast<Word>(top);
        const Word den = static_cast<Word>(bottom);
        if (!age || num <= ULLONG_MAX / age) {
            const Word product = num * age;
            const Word q = product / den, rem = product % den;
            require(q <= cap, "unbounded displacement");
            const bool round_up = rem > den - rem || (rem == den - rem && (q & 1));
            const auto shift = static_cast<long long>(q + round_up);
            return {top < 0 ? -shift : shift, q + (rem != 0)};
        }
    }
    // An exact fitted fraction may be wider than 64 bits, even at small rates.
    auto mag = own(PyNumber_Absolute(n.get()));
    auto zero = integer(0);
    auto product = own(PyNumber_Multiply(mag.get(), integer(age).get()));
    auto qr = own(PyNumber_Divmod(product.get(), d.get()));
    require(PyTuple_CheckExact(qr.get()) && PyTuple_GET_SIZE(qr.get()) == 2,
            "invalid rate");
    Word q = checked(PyTuple_GET_ITEM(qr.get(), 0));
    auto *rem = PyTuple_GET_ITEM(qr.get(), 1);
    require(q <= cap, "unbounded displacement");
    const Word charge = q + (less(zero.get(), rem) ? 1 : 0);
    auto twice = own(PyNumber_Add(rem, rem));
    // A tie rounds to even regardless of the sign. Charge always rounds out.
    if ((q & 1) ? !less(twice.get(), d.get()) : less(d.get(), twice.get())) ++q;
    const auto shift = static_cast<long long>(q);
    return {less(n.get(), zero.get()) ? -shift : shift, charge};
}

Ref project(const Names &k, PyObject *factory, PyObject *s, PyObject *event, Word at) {
    const Word anchor = checked(get(s, k.anchor).get());
    // A validated publication lives at most four seconds at 100 ppm.
    require(at >= anchor && at - anchor <= 4000000000ULL, "invalid anchor");
    const Word age = at - anchor;
    const Word growth = (age + 9999) / 10000;
    auto step = motion(k, get(s, k.rate).get(), age);
    const Word initial = checked(get(s, k.radius).get());
    require(initial <= cap && initial + growth + step.charge <= cap, "budget invariant");
    auto guard = integer(initial + growth + step.charge);
    auto center = get(s, k.offset);
    auto raw = get(s, k.pieces);
    require(PyTuple_CheckExact(raw.get()) && PyTuple_GET_SIZE(raw.get()) > 0,
            "missing majority pieces");
    const Py_ssize_t count = PyTuple_GET_SIZE(raw.get());
    // An accepted single interval has both endpoints within cap of the
    // point. Reserve two caps of signed headroom before any add/subtract.
    // Wider epochs and split regions use arbitrary-precision integers below.
    if (count == 1) {
        auto *pair = PyTuple_GET_ITEM(raw.get(), 0);
        require(PyTuple_CheckExact(pair) && PyTuple_GET_SIZE(pair) == 2, "invalid piece");
        int a = 0, b = 0, c = 0;
        const auto base = PyLong_AsLongLongAndOverflow(center.get(), &a);
        const auto lo = PyLong_AsLongLongAndOverflow(PyTuple_GET_ITEM(pair, 0), &b);
        const auto hi = PyLong_AsLongLongAndOverflow(PyTuple_GET_ITEM(pair, 1), &c);
        if (PyErr_Occurred()) throw Failed{};
        constexpr auto limit = static_cast<long long>(cap);
        if (!a && !b && !c && base >= LLONG_MIN + 2*limit && base <= LLONG_MAX - 2*limit
                && lo >= base-limit && lo <= hi && hi <= base+limit) {
            const auto x = base + step.displacement;
            const auto low = lo - static_cast<long long>(growth);
            const auto high = hi + static_cast<long long>(growth);
            const auto far = x-low > high-x ? x-low : high-x;
            require(far >= 0 && static_cast<Word>(far) <= initial + growth + step.charge,
                    "radius exceeds guard");
            auto point = own(PyLong_FromLongLong(x));
            auto utc = own(PyNumber_Add(event, point.get()));
            require(checked(utc.get()) > 0, "invalid UTC");
            auto l = own(PyLong_FromLongLong(low)), h = own(PyLong_FromLongLong(high));
            auto band = own(PyTuple_Pack(2, l.get(), h.get()));
            auto pieces = own(PyTuple_Pack(1, band.get()));
            auto radius = integer(static_cast<Word>(far));
            return own(construct(factory, point.get(), utc.get(), pieces.get(),
                                                    radius.get(), guard.get()));
        }
    }
    auto shift = own(PyLong_FromLongLong(step.displacement));
    auto point = own(PyNumber_Add(center.get(), shift.get()));
    auto utc = own(PyNumber_Add(event, point.get()));
    require(checked(utc.get()) > 0, "invalid UTC");
    auto pieces = own(PyTuple_New(count));
    auto extra = integer(growth);
    for (Py_ssize_t i = 0; i < count; ++i) {
        auto *pair = PyTuple_GET_ITEM(raw.get(), i);
        require(PyTuple_CheckExact(pair) && PyTuple_GET_SIZE(pair) == 2, "invalid piece");
        auto lo = own(PyNumber_Subtract(PyTuple_GET_ITEM(pair, 0), extra.get()));
        auto hi = own(PyNumber_Add(PyTuple_GET_ITEM(pair, 1), extra.get()));
        auto expanded = own(PyTuple_Pack(2, lo.get(), hi.get()));
        PyTuple_SET_ITEM(pieces.get(), i, expanded.release());
    }
    auto *first = PyTuple_GET_ITEM(pieces.get(), 0);
    auto *last = PyTuple_GET_ITEM(pieces.get(), count - 1);
    auto left = own(PyNumber_Subtract(point.get(), PyTuple_GET_ITEM(first, 0)));
    auto right = own(PyNumber_Subtract(PyTuple_GET_ITEM(last, 1), point.get()));
    auto *radius = less(left.get(), right.get()) ? right.get() : left.get();
    require(checked(radius) <= initial + growth + step.charge, "radius exceeds guard");
    return own(construct(factory, point.get(), utc.get(), pieces.get(),
                                            radius, guard.get()));
}

PyObject *lookup(PyObject *m, PyObject *const *args, Py_ssize_t count) {
    if (count != 5) {
        PyErr_SetString(PyExc_TypeError, "lookup expects board, factories, domain and event");
        return nullptr;
    }
    auto *board = args[0], *reply = args[1], *projection = args[2];
    auto *domain = args[3], *event = args[4];
    try {
        auto &k = names(m);
        const Word at = checked(event);
        const auto empty = [=](const char *status, PyObject *pub = Py_None) {
            return PyObject_CallFunction(reply, "sOO", status, event, pub);
        };
        View view(k, board, true);
        if (view.busy) return empty("busy");
        if (view.closed) return empty("revoked");
        const int match = PyObject_RichCompareBool(domain, view.domain.get(), Py_EQ);
        if (match < 0) return nullptr;
        if (!match) return empty("domain");
        auto *pub = view.publication.get();
        if (pub == Py_None || at < checked(view.visible.get())) return empty("unpublished");
        auto s = get(pub, k.snapshot);
        auto state = get(s.get(), k.state);
        require(PyUnicode_CheckExact(state.get()), "invalid state");
        if (state.get() != k.tracking && PyUnicode_Compare(state.get(), k.tracking) != 0 &&
            PyUnicode_Compare(state.get(), k.holdover) != 0)
            return construct(reply, state.get(), event, pub);
        // Only the input coordinate is u64. An exact deadline may lie beyond it.
        if (!less(event, get(s.get(), k.expiry).get())) return empty("stale", pub);
        auto value = project(k, projection, s.get(), event, at);
        return construct(reply, state.get(), event, pub, value.get());
    } catch (const Failed &) {
        return nullptr;
    }
}

PyObject *validate(PyObject *m, PyObject *const *args, Py_ssize_t count) {
    if (count != 3) {
        PyErr_SetString(PyExc_TypeError, "validate expects board, reply and caller time");
        return nullptr;
    }
    auto *board = args[0], *reply = args[1], *now = args[2];
    try {
        auto &k = names(m);
        if (get(reply, k.value).get() == Py_None) return get(reply, k.status).release();
        View view(k, board, false);
        if (view.busy) return Py_NewRef(k.busy);
        if (view.closed) return Py_NewRef(k.revoked);
        auto pub = get(reply, k.publication);
        if (pub.get() == Py_None || pub.get() != view.publication.get())
            return Py_NewRef(k.replaced);
        Word at = 0;
        if (!number(now, at) || at < checked(get(reply, k.event).get()))
            return Py_NewRef(k.reversed);
        auto s = get(pub.get(), k.snapshot);
        return Py_NewRef(less(now, get(s.get(), k.expiry).get()) ? k.ok : k.expired);
    } catch (const Failed &) {
        return nullptr;
    }
}

PyMethodDef methods[] = {
    {"lookup", _PyCFunction_CAST(lookup), METH_FASTCALL, "Read a provisional application estimate."},
    {"validate", _PyCFunction_CAST(validate), METH_FASTCALL, "Check publication identity and expiry."},
    {nullptr, nullptr, 0, nullptr}
};
PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "_b13_reader", nullptr, sizeof(Names), methods, nullptr, nullptr, nullptr, free_names
};
} // namespace

PyMODINIT_FUNC PyInit__b13_reader() {
    auto *m = PyModule_Create(&module);
    if (!m) return nullptr;
    auto &k = names(m);
#define INIT(key) k.key = PyUnicode_InternFromString(#key); if (!k.key) { Py_DECREF(m); return nullptr; }
    READER_KEYS(INIT)
#undef INIT
    if (PyModule_AddIntConstant(m, "compiler", _MSC_FULL_VER) < 0) {
        Py_DECREF(m);
        return nullptr;
    }
    return m;
}
