"""Independent PDP-11 opcode and flag regression checks."""
try:
    import odt_monitor as N
except ImportError:
    import new_odt as N
from pdp11 import Machine, C, V, Z
from disasm import disasm_one


def assembled(st):
    words, _ = N.assemble([st], base=0x1000)
    return words


def branch_pc(opcode, flags):
    m = Machine()
    m.load_word(0x1000, opcode | 1)
    m.R[7] = 0x1000
    m.PSW = 0o600 | flags
    m.step()
    return m.R[7]


def cmp_flags(src, dst):
    words = assembled(N.I('CMP', '#%d' % src, '#%d' % dst))
    m = Machine()
    m.load_image(0x1000, words)
    m.R[7] = 0x1000
    m.PSW = 0
    m.step()
    return m.PSW


def main():
    expected = {
        'BVS': 0o102400,
        'BHIS': 0o103000,
        'BLO': 0o103400,
    }
    for name, base in expected.items():
        assert N.BRANCH[name] == (base >> 8), name
        assert assembled(N.I(name, 1))[0] == (base | 1), name
        m = Machine()
        m.load_word(0x1000, base)
        text, _ = disasm_one(m, 0x1000)
        assert text.startswith(name), (name, text)

    assert branch_pc(0o102400, V) == 0x1004
    assert branch_pc(0o102400, 0) == 0x1002
    assert branch_pc(0o103000, 0) == 0x1004
    assert branch_pc(0o103000, C) == 0x1002
    assert branch_pc(0o103400, C) == 0x1004
    assert branch_pc(0o103400, 0) == 0x1002

    flags = cmp_flags(3, 5)
    assert flags & C and not flags & Z
    flags = cmp_flags(5, 3)
    assert not flags & C and not flags & Z
    flags = cmp_flags(5, 5)
    assert flags & Z

    m = Machine()
    m.load_image(0x1000, [0o012737, 0o000776, 0o007714, 0o103400])
    _, next_pc = disasm_one(m, 0x1000)
    assert next_pc == 0x1006
    text, _ = disasm_one(m, next_pc)
    assert text.startswith('BLO'), text

    print('opcode tests: OK')


if __name__ == '__main__':
    main()
