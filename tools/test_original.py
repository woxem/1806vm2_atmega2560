from odt_original import *
from pdp11 import Machine


def boot(keys=b'', steps=300000, sp=0, pc=O('0165020')):
    b = build()
    m = Machine()
    m.load_image(0, init_memory())
    m.load_image(ROM_START, b.rom)
    m.R[6] = sp
    m.R[7] = pc
    m.PSW = O('0000600')
    m.rx_queue.extend(keys)
    try:
        m.run(steps)
    except Exception as e:
        print('  EXC:', e)
    return m


scenarios = [
    ('empty', b''),
    ('M', b'M\r'),
    ('digit 0 then CR', b'0\r'),
    ('digit 7 then CR', b'7\r'),
    ('digit 1 then CR', b'1\r'),
    ('digit 8 then CR', b'8\r'),
    ('G (go to 001000 test)', b'G\r'),
    ('/ open addr 1000', b'/1000\r'),
    ('1000/ open addr', b'1000/\r'),
    ('R0 register', b'R0/\r'),
    ('unknown key x', b'x\r'),
    ('backspace', b'12\x08\r'),
]

for name, keys in scenarios:
    m = boot(keys)
    print('%-24s in=%r\n   out=%r halted=%s PC=%06o SP=%06o R2=%06o R3=%06o' %
          (name, keys, bytes(m.tx_buffer), m.halted, m.R[7], m.R[6], m.R[2], m.R[3]))
