"""Regression scenarios for the rewritten LSI-11 ODT monitor."""
try:
    import odt_monitor as N
except ImportError:
    import new_odt as N
from pdp11 import Machine


def boot(keys=b'', steps=400000):
    rom, _ = N.build()
    m = Machine()
    m.load_image(0, N.init_memory())
    m.load_image(N.ROM_START, rom)
    m.R[6] = 0
    m.R[7] = N.MAIN_START
    m.PSW = 0o600
    m.rx_queue.extend(keys)
    err = None
    try:
        m.run(steps)
    except Exception as e:
        err = str(e)
    return m, err


def output(m):
    return bytes(m.tx_buffer)


def check_core():
    cases = [
        (b'123M\r', b'000123'),
        (b'1000/\r', b'1000/105737'),
        (b'1000/1234\r1000/\r', b'1000/001234'),
        (b'1000/1234+', b'001002/177564'),
        (b'R0/+', b'R1/000000'),
    ]
    for keys, expected in cases:
        m, err = boot(keys)
        assert err is None, (keys, err)
        assert expected in output(m), (keys, output(m))


def check_psw_and_registers():
    for keys in (b'$/+', b'$/^'):
        m, err = boot(keys)
        assert err is None, err
        out = output(m)
        assert b'R8' not in out and b'R9' not in out, out
        assert out.endswith(b'\r\n@'), out

    m, err = boot(b'R7/+')
    assert err is None, err
    assert b'R0/000000' in output(m), output(m)
    assert m.read_word(N.ODT_CUR_ADDR) == N.ODT_R0

    m, err = boot(b'R0/^')
    assert err is None, err
    assert b'R7/001000' in output(m), output(m)
    assert m.read_word(N.ODT_CUR_ADDR) == N.ODT_PC


def check_invalid_cell():
    m, err = boot(b'1000/x\r')
    assert err is None, err
    assert b'x?\r\n@' in output(m), output(m)
    assert m.read_word(0o1000) == 0o105737

    m, err = boot(b'1000/12x3\r')
    assert err is None, err
    assert b'12x?' in output(m), output(m)
    assert m.read_word(0o1000) == 0o105737


def check_lf_suppression():
    m, err = boot(b'\r\nM\r')
    assert err is None, err
    one_lf_prompts = output(m).count(b'@')

    m, err = boot(b'\r\n\nM\r')
    assert err is None, err
    two_lf_prompts = output(m).count(b'@')
    assert two_lf_prompts == one_lf_prompts + 1, (one_lf_prompts, two_lf_prompts)
    assert b'000000' in output(m)


def check_psw_indirect():
    m, err = boot(b'1000/1234\r$/@')
    assert err is None, err
    assert b'001234/000000' in output(m), output(m)
    assert m.read_word(N.ODT_CUR_ADDR) == 0o1234
    assert m.read_word(N.ODT_IS_REG) == 0

    m, err = boot(b'7720/1234@')
    assert err is None, err
    assert b'001234/000000' in output(m), output(m)
    assert m.read_word(N.ODT_CUR_ADDR) == 0o1234
    assert m.read_word(N.ODT_IS_REG) == 0


def check_open_from_cell():
    for keys, address, expected in (
        (b'400/2/', 0o2, b'2/000600'),
        (b'400/0/', 0, b'0/165200'),
    ):
        m, err = boot(keys)
        assert err is None, (keys, err)
        assert expected in output(m), (keys, output(m))
        assert m.read_word(N.ODT_CUR_ADDR) == address, (keys, oct(m.read_word(N.ODT_CUR_ADDR)))

    m, err = boot(b'400/111111\r400/')
    assert err is None, err
    assert b'400/111111' in output(m), output(m)
    assert m.read_word(0o400) == 0o111111

    m, err = boot(b'400//')
    assert err is None, err
    assert b'400/000000 /000000' in output(m), output(m)


def check_nxm():
    for address in (0o14000, 0o164000, 0o170000, 0o177570):
        keys = ('%06o/' % address).encode()
        m, err = boot(keys)
        assert err is None, (keys, err)
        out = output(m)
        assert keys + b'?\r\n@' in out, (keys, out)
        assert m.read_word(N.ODT_CUR_ADDR) == address

    m, err = boot(b'13776/123\r13776/\r')
    assert err is None, err
    assert b'13776/000123' in output(m), output(m)
    assert m.read_word(0o13776) == 0o123

    m, err = boot(b'165200/123\r')
    assert err is None, err
    assert b'123?' in output(m), output(m)
    assert m.read_word(N.ROM_START) == N.MAIN_START


def check_rom_layout():
    rom, _ = N.build()
    assert len(rom) == 768
    assert N.ROM_START + 2 * len(rom) - 2 == 0o167776
    assert max(i for i, word in enumerate(rom) if word) < len(rom)
    for addr in (0, 4, 0o10):
        index = (addr - N.ROM_START) // 2 if addr >= N.ROM_START else addr // 2
        assert rom[index] == N.MAIN_START, oct(addr)
        assert rom[index + 1] == 0o600, oct(addr + 2)
    index = (N.HALT_VECTOR - N.ROM_START) // 2
    assert rom[index] == N.ADDR_HALT_ENTRY, oct(N.HALT_VECTOR)
    assert rom[index + 1] == 0o600, oct(N.HALT_VECTOR + 2)
    for addr in (N.ADDR_PUTC, N.ADDR_GETC, N.ADDR_PRTOCT, N.ADDR_BANNER):
        assert rom[(addr - N.ROM_START) // 2] != 0, oct(addr)
    ram = N.init_memory()
    for addr in (0, 4, 0o10):
        assert ram[addr // 2] == N.MAIN_START, oct(addr)
        assert ram[(addr + 2) // 2] == 0o600, oct(addr + 2)
    assert ram[0o170 // 2] == N.ADDR_HALT_ENTRY, oct(0o170)
    assert ram[(0o170 + 2) // 2] == 0o600, oct(0o172)


def main():
    check_core()
    check_psw_and_registers()
    check_invalid_cell()
    check_lf_suppression()
    check_psw_indirect()
    check_open_from_cell()
    check_nxm()
    check_rom_layout()
    print('ODT regression tests: OK')


if __name__ == '__main__':
    main()
