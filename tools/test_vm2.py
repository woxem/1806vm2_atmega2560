import odt_monitor as N
from pdp11 import Machine


def boot(keys=b'', sp=0, cpc=0, cps=0):
    rom, _ = N.build()
    m = Machine()
    m.load_image(0, N.init_memory())
    m.load_image(N.ROM_START, rom)
    m.R[6] = sp
    m.R[7] = N.MAIN_START
    m.PSW = 0o600
    m.cpc = cpc
    m.cpsw = cps
    m.rx_queue.extend(keys)
    err = None
    try:
        m.run(400000)
    except Exception as e:
        err = str(e)
    return m, err


def check_go():
    m, err = boot(b'1000G')
    assert err is None, err
    assert b'!' in bytes(m.tx_buffer), bytes(m.tx_buffer)
    assert m.halted
    assert m.cpc == 0o1000, oct(m.cpc)
    assert not (m.cpsw & 0o400), oct(m.cpsw)


def check_entry_context():
    m, err = boot(b'G', sp=0o776, cpc=0o2000, cps=0o200)
    assert err is None, err
    assert m.cpc == 0o2000, oct(m.cpc)
    assert m.R[7] == 0o2002, oct(m.R[7])
    assert m.read_word(N.ODT_PC) == 0o2000
    assert m.read_word(N.ODT_SP) == 0o776


def check_halt_entry():
    rom, _ = N.build()
    m = Machine()
    m.load_image(0, N.init_memory())
    m.load_image(N.ROM_START, rom)
    m.R[6] = 0
    m.R[7] = N.ADDR_HALT_ENTRY
    m.PSW = 0o600
    m.cpc = 0o402
    m.cpsw = 0o600
    m.run(20000)
    out = bytes(m.tx_buffer)
    assert b'000402' in out, out
    assert b'H1806VM2 ODT' not in out, out
    assert bytes([12]) not in out, out
    assert m.read_word(N.ODT_PC) == 0o402
    assert m.read_word(N.ODT_ENTRY_FLAG) == 0


def check_rti_h_bit():
    m = Machine()
    m.load_word(0o1000, 0o2)
    m.R[6] = 0o2000
    m.write_word(0o2000, 0o400)
    m.write_word(0o2002, 0)
    m.R[7] = 0o1000
    m.PSW = 0o600
    m.step()
    assert m.R[7] == 0o400
    assert m.PSW & 0o400, oct(m.PSW)

    m = Machine()
    m.load_word(0o1000, 0o2)
    m.R[6] = 0o2000
    m.write_word(0o2000, 0o160000)
    m.write_word(0o2002, 0)
    m.R[7] = 0o1000
    m.PSW = 0o600
    m.step()
    assert m.R[7] == 0o160000
    assert not (m.PSW & 0o400), oct(m.PSW)


def main():
    check_go()
    check_entry_context()
    check_halt_entry()
    check_rti_h_bit()
    print('VM2 context/GO/RTI tests: OK')


if __name__ == '__main__':
    main()
