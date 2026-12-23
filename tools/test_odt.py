import odt_monitor as N
from pdp11 import Machine


def boot(keys=b'', steps=400000, sp=0, pc=N.MAIN_START, im=None):
    rom, labels = N.build()
    m = Machine()
    m.load_image(0, N.init_memory() if im is None else im)
    m.load_image(N.ROM_START, rom)
    m.R[6] = sp
    m.R[7] = pc
    m.PSW = 0o600
    m.rx_queue.extend(keys)
    err = None
    try:
        m.run(steps)
    except Exception as e:
        err = str(e)
    return m, err


cases = [
    ('empty', b''),
    ('M', b'M\r'),
    ('123M', b'123M\r'),
    ('digits', b'01234567\r'),
    ('8 bad', b'8\r'),
    ('G', b'G\r'),
    ('2000G', b'2000G'),
    ('examine 1000', b'1000/\r'),
    ('examine twice (no erase)', b'1000/\r1000/\r'),
    ('slash-first /1000', b'/1000\r'),
    ('deposit 1234', b'1000/1234\r1000/\r'),
    ('reprint / without digits', b'1000//'),
    ('open address from cell', b'400/2/'),
    ('open zero from cell', b'400/0/'),
    ('plus', b'1000/1234+\r'),
    ('minus', b'1000/1234^\r'),
    ('indirect @', b'1000/1234@\r'),
    ('G in cell', b'2000/1234G'),
    ('R0/', b'R0/\r'),
    ('R7/', b'R7/\r'),
    ('7R/ (number first)', b'7R/\r'),
    ('R0 then +', b'R0/+'),
    ('deposit R0', b'R0/123\rR0/\r'),
    ('PSW $/', b'$/\r'),
    ('backspace number', b'12\x08' + b'3/\r'),
    ('backspace large', b'100000\x08\r'),
    ('unknown x', b'x\r'),
    ('LF after CR', b'\r\nM\r'),
    ('SP=0 then G', b'7714/0\rG'),
    ('SP=1 then G', b'7714/1\rG'),
]
for name, keys in cases:
    m, err = boot(keys)
    print('%-26s out=%r halted=%s PC=%06o SP=%06o%s' %
          (name, bytes(m.tx_buffer)[-70:], m.halted, m.R[7], m.R[6],
           (' ERR=' + err) if err else ''))
