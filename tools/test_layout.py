"""Original monitor with ONLY the ROM layout fixed, to expose logic bugs."""
import sys

import os
_HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(_HERE, 'odt_original.py')).read()
src = src.replace("ADDR_PUTC = O('0166400')", "ADDR_PUTC = O('0167000')")
src = src.replace("ADDR_GETC = O('0166440')", "ADDR_GETC = O('0167100')")
src = src.replace("ADDR_PRTOCT = O('0166600')", "ADDR_PRTOCT = O('0167300')")
src = src.replace("ADDR_BANNER = O('0166700')", "ADDR_BANNER = O('0167400')")
ns = {}
exec(compile(src, 'odt_layout', 'exec'), ns)
O = ns['O']
ROM_START = ns['ROM_START']
init_memory = ns['init_memory']

from pdp11 import Machine


def boot(keys=b'', steps=400000, sp=0, pc=O('0165020'), im=None):
    b = ns['build']()
    m = Machine()
    m.load_image(0, init_memory() if im is None else im)
    m.load_image(ROM_START, b.rom)
    m.R[6] = sp
    m.R[7] = pc
    m.PSW = O('0000600')
    m.rx_queue.extend(keys)
    err = None
    try:
        m.run(steps)
    except Exception as e:
        err = str(e)
    return m, err, b


if __name__ == '__main__':
    scenarios = [
        ('empty', b''),
        ('M', b'M\r'),
        ('123M', b'123M\r'),
        ('digits 0-7', b'01234567\r'),
        ('8 bad', b'8\r'),
        ('G', b'G\r'),
        ('1000/ CR', b'1000/\r'),
        ('/1000 CR', b'/1000\r'),
        ('1000/1234/ CR', b'1000/1234/\r'),
        ('1000/1234+ CR', b'1000/1234+\r'),
        ('1000/1234^ CR', b'1000/1234^\r'),
        ('1000/1234@ CR', b'1000/1234@\r'),
        ('1000/1234G', b'1000/1234G'),
        ('R0/', b'R0/\r'),
        ('R7/', b'R7/\r'),
        ('7R/', b'7R/\r'),
        ('$/ ', b'$/\r'),
        ('bs', b'123\x08\x08\r'),
        ('unknown', b'x\r'),
        ('LF after CR', b'\r\nM\r'),
    ]
    for name, keys in scenarios:
        m, err, b = boot(keys)
        print('%-18s in=%-16r out=%r halted=%s PC=%06o SP=%06o%s' %
              (name, keys, bytes(m.tx_buffer), m.halted, m.R[7], m.R[6],
               (' ERR=' + err) if err else ''))
