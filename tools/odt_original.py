"""Exact port of the user's build_odt_rom()/init_memory() to Python (octal via strings)."""

def O(s):
    return int(s, 8)

ROM_START = O('0165000')
ROM_WORDS = 1024

# RAM variables (octal addresses)
ODT_R0 = O('0007700'); ODT_R1 = O('0007702'); ODT_R2 = O('0007704')
ODT_R3 = O('0007706'); ODT_R4 = O('0007710'); ODT_R5 = O('0007712')
ODT_SP = O('0007714'); ODT_PC = O('0007716'); ODT_PSW = O('0007720')
ODT_CUR_ADDR = O('0007722'); ODT_IS_REG = O('0007724'); ODT_LAST_CH = O('0007726')
ODT_SYS_SP = O('0007700')

ADDR_PUTC = O('0166400')
ADDR_GETC = O('0166440')
ADDR_PRTOCT = O('0166600')
ADDR_BANNER = O('0166700')


class B:
    def __init__(self):
        self.rom = [0] * ROM_WORDS
        self.w = 0

    def emit(self, *words):
        for x in words:
            self.rom[self.w] = x
            self.w += 1

    def label(self):
        return self.w

    def addr(self, lbl):
        return ROM_START + (lbl << 1)

    def if_eq_jmp(self, val, target):
        self.emit(O('0020027'), val)      # CMP R0,#val
        self.emit(O('0001002'))           # BNE .+6
        self.emit(O('0000137'), target)   # JMP @#target

    def patch_if_eq(self, val):
        """emit if_eq_jmp with target 0, return index of target word to patch."""
        idx = self.w + 4
        self.if_eq_jmp(val, 0)
        return idx


def build():
    b = B()
    rom = b.rom

    # vectors 0165000..0165012
    rom[0] = O('0165020'); rom[1] = O('0000600')
    rom[2] = O('0165020'); rom[3] = O('0000600')
    rom[4] = O('0165020'); rom[5] = O('0000600')

    # --- 0165020: save registers, check user SP ---
    b.w = (O('0165020') - ROM_START) >> 1
    b.emit(O('0010037'), ODT_R0)
    b.emit(O('0010137'), ODT_R1)
    b.emit(O('0010237'), ODT_R2)
    b.emit(O('0010337'), ODT_R3)
    b.emit(O('0010437'), ODT_R4)
    b.emit(O('0010537'), ODT_R5)

    b.emit(O('0010600'))                       # MOV SP,R0
    b.emit(O('0032700'), O('0000001'))         # BIT #1,R0
    br_sp_bad1 = b.label(); b.w += 1
    b.emit(O('0020027'), O('0000004'))
    br_sp_bad2 = b.label(); b.w += 1
    b.emit(O('0020027'), O('0007674'))
    br_sp_bad3 = b.label(); b.w += 1

    b.emit(O('0012637'), ODT_PC)
    b.emit(O('0012637'), ODT_PSW)
    b.emit(O('0010637'), ODT_SP)
    br_sp_ok = b.label(); b.w += 1

    lbl_sp_def = b.label()
    rom[br_sp_bad1] = O('0001000') | ((lbl_sp_def - (br_sp_bad1 + 1)) & 0o377)
    rom[br_sp_bad2] = O('0103400') | ((lbl_sp_def - (br_sp_bad2 + 1)) & 0o377)
    rom[br_sp_bad3] = O('0101000') | ((lbl_sp_def - (br_sp_bad3 + 1)) & 0o377)
    b.emit(O('0012737'), O('0000776'), ODT_SP)
    b.emit(O('0012737'), O('0001000'), ODT_PC)
    b.emit(O('0012737'), O('0000200'), ODT_PSW)

    lbl_ban_start = b.label()
    rom[br_sp_ok] = O('0000400') | ((lbl_ban_start - (br_sp_ok + 1)) & 0o377)
    b.emit(O('0012706'), ODT_SYS_SP)           # MOV #ODT_SYS_SP,SP
    b.emit(O('0005037'), ODT_LAST_CH)          # CLR @#ODT_LAST_CH
    b.emit(O('0012701'), ADDR_BANNER)          # MOV #ADDR_BANNER,R1
    lbl_ban = b.label()
    b.emit(O('0112100'))                       # MOVB (R1)+,R0
    b.emit(O('0001403'))                       # BEQ +3
    b.emit(O('0004737'), ADDR_PUTC)            # JSR PC,@#PUTC
    b.emit(O('0000400') | ((lbl_ban - (b.w + 1)) & 0o377))

    # --- main loop '@' ---
    lbl_prompt = b.label()
    ADDR_PROMPT = b.addr(lbl_prompt)
    b.emit(O('0012706'), ODT_SYS_SP)
    b.emit(O('0012700'), O('0000015'))
    b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0012700'), O('0000012'))
    b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0012700'), O('0000100'))         # '@'
    b.emit(O('0004737'), ADDR_PUTC)

    b.emit(O('0005002'))                       # CLR R2
    b.emit(O('0005003'))                       # CLR R3
    lbl_in1 = b.label()
    addr_in1 = b.addr(lbl_in1)
    b.emit(O('0004737'), ADDR_GETC)

    b.if_eq_jmp(O('0000015'), ADDR_PROMPT)     # CR -> prompt
    b.if_eq_jmp(O('0000012'), ADDR_PROMPT)     # LF -> prompt
    patch_cbs1 = b.patch_if_eq(O('0000010'))   # BS
    patch_cbs2 = b.patch_if_eq(O('0000177'))   # DEL
    # digits '0'..'7'
    b.emit(O('0020027'), O('0000060'))
    br_notdig1 = b.label(); b.w += 1
    b.emit(O('0020027'), O('0000067'))
    br_notdig2 = b.label(); b.w += 1
    b.emit(O('0006302'), O('0006302'), O('0006302'))   # ASL R2 x3
    b.emit(O('0162700'), O('0000060'))         # SUB #'0',R0
    b.emit(O('0050002'))                       # ?? (CLR R2?)
    b.emit(O('0012703'), O('0000001'))         # MOV #1,R3
    b.emit(O('0000137'), addr_in1)             # JMP @#addr_in1
    lbl_cmd_tbl = b.label()
    rom[br_notdig1] = O('0103400') | ((lbl_cmd_tbl - (br_notdig1 + 1)) & 0o377)  # BLO
    rom[br_notdig2] = O('0101000') | ((lbl_cmd_tbl - (br_notdig2 + 1)) & 0o377)  # BHI
    patch_open1 = b.patch_if_eq(O('0000057'))  # '/'
    patch_reg1 = b.patch_if_eq(O('0000122'))   # 'R'
    patch_reg2 = b.patch_if_eq(O('0000162'))   # 'r'
    patch_psw1 = b.patch_if_eq(O('0000044'))   # '$'
    patch_psw2 = b.patch_if_eq(O('0000123'))   # 'S'
    patch_psw3 = b.patch_if_eq(O('0000163'))   # 's'
    patch_m1 = b.patch_if_eq(O('0000115'))     # 'M'
    patch_m2 = b.patch_if_eq(O('0000155'))     # 'm'
    patch_go1 = b.patch_if_eq(O('0000107'))    # 'G'
    patch_go2 = b.patch_if_eq(O('0000147'))    # 'g'
    lbl_err = b.label()
    addr_err = b.addr(lbl_err)
    b.emit(O('0012700'), O('0000077'))         # '?'
    b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0000137'), ADDR_PROMPT)          # JMP @#ADDR_PROMPT

    # backspace in command line
    lbl_cbs = b.label()
    rom[patch_cbs1] = b.addr(lbl_cbs)
    rom[patch_cbs2] = b.addr(lbl_cbs)
    b.emit(O('0042702'), O('0000007'))         # BIC #7,R2
    b.emit(O('0006202'), O('0006202'), O('0006202'))  # ASR R2 x3
    b.emit(O('0000137'), addr_in1)

    # 'R'/'r'
    lbl_reg = b.label()
    addr_reg = b.addr(lbl_reg)
    rom[patch_reg1] = addr_reg
    rom[patch_reg2] = addr_reg
    b.emit(O('0005703'))                       # TST R3
    b.emit(O('0001007'))                       # BEQ +7?
    b.emit(O('0004737'), ADDR_GETC)
    b.emit(O('0020027'), O('0000060'))
    b.emit(O('0103402'))                       # BLO +2
    b.emit(O('0020027'), O('0000067'))
    b.emit(O('0101402'))                       # BHI +2
    b.emit(O('0000137'), addr_err)
    b.emit(O('0010002'))                       # MOV R0,R2
    b.emit(O('0042702'), O('0177770'))         # BIC #0o177770,R2
    b.emit(O('0006302'))                       # ASL R2
    b.emit(O('0062702'), ODT_R0)               # ADD R2,ODT_R0? (dest absolute? no: 0o062702 = "06" "27" "02": ADD #imm? see disasm)
    b.emit(O('0010237'), ODT_CUR_ADDR)
    b.emit(O('0012737'), O('0000001'), ODT_IS_REG)
    b.emit(O('0012703'), O('0000001'))
    b.emit(O('0004737'), ADDR_GETC)
    patch_open2 = b.patch_if_eq(O('0000057'))
    b.emit(O('0000137'), addr_err)

    # '$','S','s'
    lbl_psw = b.label()
    addr_psw = b.addr(lbl_psw)
    rom[patch_psw1] = addr_psw
    rom[patch_psw2] = addr_psw
    rom[patch_psw3] = addr_psw
    b.emit(O('0012702'), ODT_PSW)              # MOV #ODT_PSW,R2
    b.emit(O('0010237'), ODT_CUR_ADDR)
    b.emit(O('0012737'), O('0000001'), ODT_IS_REG)
    b.emit(O('0012703'), O('0000001'))
    lbl_psw_wait = b.label()
    addr_psw_wait = b.addr(lbl_psw_wait)
    b.emit(O('0004737'), ADDR_GETC)
    patch_open3 = b.patch_if_eq(O('0000057'))
    b.if_eq_jmp(O('0000123'), addr_psw_wait)   # 'S'
    b.if_eq_jmp(O('0000163'), addr_psw_wait)   # 's'
    b.emit(O('0000137'), addr_err)

    # 'M'/'m'
    lbl_maint = b.label()
    addr_maint = b.addr(lbl_maint)
    rom[patch_m1] = addr_maint
    rom[patch_m2] = addr_maint
    b.emit(O('0012700'), O('0000015'))
    b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0012700'), O('0000012'))
    b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0012702'), O('0000000'))
    b.emit(O('0004737'), ADDR_PRTOCT)
    b.emit(O('0000137'), ADDR_PROMPT)

    # 'G'/'g'
    lbl_go = b.label()
    addr_go = b.addr(lbl_go)
    rom[patch_go1] = addr_go
    rom[patch_go2] = addr_go
    b.emit(O('0005703'))                       # TST R3
    b.emit(O('0001404'))                       # BEQ +4
    b.emit(O('0042702'), O('0000001'))         # BIC #1,R2
    b.emit(O('0010237'), ODT_PC)               # MOV R2,@#ODT_PC
    lbl_go_exec = b.label()
    addr_go_exec = b.addr(lbl_go_exec)
    b.emit(O('0012700'), O('0000015')); b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0012700'), O('0000012')); b.emit(O('0004737'), ADDR_PUTC)
    # check user SP before RTI
    b.emit(O('0013706'), ODT_SP)               # MOV @#ODT_SP,R6
    b.emit(O('0032706'), O('0000001'))         # BIT #1,R6
    b.emit(O('0001004'))                       # BEQ +4
    b.emit(O('0020627'), O('0000010'))         # CMP #0o10,R6? (0o020627 = "02" "06" "27": CMP R6,#imm?)
    b.emit(O('0103402'))                       # BLO +2
    b.emit(O('0020627'), O('0007676'))
    b.emit(O('0101402'))                       # BHI +2
    b.emit(O('0012706'), O('0000776'))         # MOV #0o776,SP
    b.emit(O('0013700'), ODT_PSW)              # MOV @#ODT_PSW,R0
    b.emit(O('0042700'), O('0000400'))         # BIC #0o400,R0
    b.emit(O('0010046'))                       # MOV R0,-(SP)
    b.emit(O('0013746'), ODT_PC)               # MOV @#ODT_PC,-(SP)
    b.emit(O('0013700'), ODT_R0)
    b.emit(O('0013701'), ODT_R1)
    b.emit(O('0013702'), ODT_R2)
    b.emit(O('0013703'), ODT_R3)
    b.emit(O('0013704'), ODT_R4)
    b.emit(O('0013705'), ODT_R5)
    b.emit(O('0000002'))                       # RTI

    # open cell or register
    lbl_open = b.label()
    addr_open = b.addr(lbl_open)
    rom[patch_open1] = addr_open
    rom[patch_open2] = addr_open
    rom[patch_open3] = addr_open
    b.emit(O('0005703'))                       # TST R3
    b.emit(O('0001405'))                       # BEQ +5
    b.emit(O('0042702'), O('0000001'))         # BIC #1,R2
    b.emit(O('0010237'), ODT_CUR_ADDR)         # MOV R2,@#ODT_CUR_ADDR
    b.emit(O('0005037'), ODT_IS_REG)           # CLR @#ODT_IS_REG
    lbl_show = b.label()
    addr_show = b.addr(lbl_show)
    b.emit(O('0013704'), ODT_CUR_ADDR)         # MOV @#ODT_CUR_ADDR,R4
    b.emit(O('0011402'))                       # MOVB R4,R2? (0o011402 = "01" "14" "02": MOVB R4? see disasm)
    b.emit(O('0004737'), ADDR_PRTOCT)
    b.emit(O('0012700'), O('0000040'))         # ' '
    b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0005002'))                       # CLR R2
    b.emit(O('0005003'))                       # CLR R3
    lbl_in2 = b.label()
    addr_in2 = b.addr(lbl_in2)
    b.emit(O('0004737'), ADDR_GETC)
    b.if_eq_jmp(O('0000057'), addr_show)       # '/' -> show again
    patch_bs1 = b.patch_if_eq(O('0000010'))
    patch_bs2 = b.patch_if_eq(O('0000177'))
    patch_ec1 = b.patch_if_eq(O('0000015'))    # Enter
    patch_ec2 = b.patch_if_eq(O('0000012'))    # LF
    patch_ec3 = b.patch_if_eq(O('0000053'))    # '+'
    patch_ec4 = b.patch_if_eq(O('0000136'))    # '^'
    patch_ec5 = b.patch_if_eq(O('0000100'))    # '@'
    patch_ec6 = b.patch_if_eq(O('0000115'))    # 'M'
    patch_ec7 = b.patch_if_eq(O('0000155'))    # 'm'
    patch_ego1 = b.patch_if_eq(O('0000107'))   # 'G'
    patch_ego2 = b.patch_if_eq(O('0000147'))   # 'g'
    b.emit(O('0020027'), O('0000060'))
    br_ign1 = b.label(); b.w += 1
    b.emit(O('0020027'), O('0000067'))
    br_ign2 = b.label(); b.w += 1
    b.emit(O('0006302'), O('0006302'), O('0006302'))  # ASL R2 x3
    b.emit(O('0162700'), O('0000060'))         # SUB #'0',R0
    b.emit(O('0050002'))                       # ??
    b.emit(O('0012703'), O('0000001'))
    b.emit(O('0000137'), addr_in2)
    lbl_ign_key = b.label()
    rom[br_ign1] = O('0103400') | ((lbl_ign_key - (br_ign1 + 1)) & 0o377)
    rom[br_ign2] = O('0101000') | ((lbl_ign_key - (br_ign2 + 1)) & 0o377)
    b.emit(O('0000137'), addr_in2)             # JMP @#addr_in2 (ignore key)
    # backspace in cell
    lbl_bs = b.label()
    addr_bs = b.addr(lbl_bs)
    rom[patch_bs1] = addr_bs
    rom[patch_bs2] = addr_bs
    b.emit(O('0042702'), O('0000007'))
    b.emit(O('0006202'))
    b.emit(O('0006202'))
    b.emit(O('0006202'))
    b.emit(O('0000137'), addr_in2)
    # save cell subroutine
    lbl_save = b.label()
    addr_save = b.addr(lbl_save)
    b.emit(O('0005703'))                       # TST R3
    b.emit(O('0001402'))                       # BEQ +2
    b.emit(O('0013704'), ODT_CUR_ADDR)
    b.emit(O('0010214'))                       # MOV R4,@#? (0o010214 = "01" "02" "14": MOV R2? see disasm)
    b.emit(O('0000207'))                       # RTS PC
    # 'G' inside open cell
    lbl_ego = b.label()
    rom[patch_ego1] = b.addr(lbl_ego)
    rom[patch_ego2] = b.addr(lbl_ego)
    b.emit(O('0004737'), addr_save)            # JSR PC,@#save
    b.emit(O('0005737'), ODT_IS_REG)           # TST @#ODT_IS_REG
    b.emit(O('0001003'))                       # BEQ +3
    b.emit(O('0013737'), ODT_CUR_ADDR, ODT_PC) # MOV @#ODT_CUR_ADDR,@#ODT_PC
    b.emit(O('0000137'), addr_go_exec)
    # close cell
    lbl_endcell = b.label()
    addr_endcell = b.addr(lbl_endcell)
    rom[patch_ec1] = addr_endcell
    rom[patch_ec2] = addr_endcell
    rom[patch_ec3] = addr_endcell
    rom[patch_ec4] = addr_endcell
    rom[patch_ec5] = addr_endcell
    rom[patch_ec6] = addr_endcell
    rom[patch_ec7] = addr_endcell
    b.emit(O('0004737'), addr_save)
    b.if_eq_jmp(O('0000015'), ADDR_PROMPT)
    b.if_eq_jmp(O('0000115'), addr_maint)
    b.if_eq_jmp(O('0000155'), addr_maint)
    patch_lf1 = b.patch_if_eq(O('0000012'))
    patch_lf2 = b.patch_if_eq(O('0000053'))
    patch_up = b.patch_if_eq(O('0000136'))
    # '@' indirect jump
    b.emit(O('0013704'), ODT_CUR_ADDR)
    b.emit(O('0011404'))                       # MOVB? (0o011404 = "01" "14" "04": MOV R4,PC? see disasm)
    b.emit(O('0042704'), O('0000001'))         # BIC #1,R4
    b.emit(O('0010437'), ODT_CUR_ADDR)         # MOV R4,@#ODT_CUR_ADDR
    b.emit(O('0005037'), ODT_IS_REG)
    b.emit(O('0000137'))
    jmp_pnext1 = b.label(); b.w += 1
    # LF / '+' (+2)
    lbl_lf = b.label()
    rom[patch_lf1] = b.addr(lbl_lf)
    rom[patch_lf2] = b.addr(lbl_lf)
    b.emit(O('0062737'), O('0000002'), ODT_CUR_ADDR)  # ADD #2,@#ODT_CUR_ADDR
    b.emit(O('0000137'))
    jmp_pnext2 = b.label(); b.w += 1
    # '^' (-2)
    lbl_up = b.label()
    rom[patch_up] = b.addr(lbl_up)
    b.emit(O('0162737'), O('0000002'), ODT_CUR_ADDR)  # SUB #2,@#ODT_CUR_ADDR
    # next line
    lbl_pnext = b.label()
    addr_pnext = b.addr(lbl_pnext)
    rom[jmp_pnext1] = addr_pnext
    rom[jmp_pnext2] = addr_pnext
    b.emit(O('0012700'), O('0000015')); b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0012700'), O('0000012')); b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0013704'), ODT_CUR_ADDR)         # MOV @#ODT_CUR_ADDR,R4
    b.emit(O('0020427'), ODT_R0)               # CMP R4,@#ODT_R0? (0o020427 = "02" "04" "27": CMP R4? see disasm)
    br_not_reg_r1 = b.label(); b.w += 1
    b.emit(O('0020427'), ODT_PC)
    br_not_reg_r2 = b.label(); b.w += 1
    b.emit(O('0012700'), O('0000122')); b.emit(O('0004737'), ADDR_PUTC)  # 'R'
    b.emit(O('0010400'))                       # MOV R0,R0? (0o010400 = "01" "04" "00": MOV R4,R0)
    b.emit(O('0162700'), O('0000000'))         # SUB #0,R0? (0o162700 = "16" "27" "00": SUB #imm? see disasm)
    b.emit(O('0006200'))                       # ASR R0
    b.emit(O('0062700'), O('0000060'))         # ADD #'0',R0
    b.emit(O('0004737'), ADDR_PUTC)
    br_to_slash = b.label(); b.w += 1
    lbl_prt_addr = b.label()
    rom[br_not_reg_r1] = O('0103400') | ((lbl_prt_addr - (br_not_reg_r1 + 1)) & 0o377)
    rom[br_not_reg_r2] = O('0101000') | ((lbl_prt_addr - (br_not_reg_r2 + 1)) & 0o377)
    b.emit(O('0010402'))                       # MOV R0,R2 (0o010402 = "01" "04" "02": MOV R4,R2)
    b.emit(O('0004737'), ADDR_PRTOCT)
    lbl_slash = b.label()
    rom[br_to_slash] = O('0000400') | ((lbl_slash - (br_to_slash + 1)) & 0o377)
    b.emit(O('0012700'), O('0000057')); b.emit(O('0004737'), ADDR_PUTC)  # '/'
    b.emit(O('0000137'), addr_show)

    # --- PUTC (0166400) ---
    b.w = (ADDR_PUTC - ROM_START) >> 1
    b.emit(O('0105737'), O('0177564'))         # TSTB @#0177564
    b.emit(O('0100375'))                       # BPL .-4?
    b.emit(O('0110037'), O('0177566'))         # MOVB R0,@#0177566
    b.emit(O('0000207'))                       # RTS PC

    # --- GETC (0166440) ---
    b.w = (ADDR_GETC - ROM_START) >> 1
    lbl_getc_wait = b.label()
    addr_getc_wait = b.addr(lbl_getc_wait)
    b.emit(O('0105737'), O('0177560'))         # TSTB @#0177560
    b.emit(O('0100375'))                       # BPL loop
    b.emit(O('0013700'), O('0177562'))         # MOV @#0177562,R0
    b.emit(O('0042700'), O('0177600'))         # BIC #0o177600,R0
    b.emit(O('0020027'), O('0000012'))         # CMP R0,#LF
    br_not_lf = b.label(); b.w += 1
    b.emit(O('0023727'), ODT_LAST_CH, O('0000015'))  # CMP @#ODT_LAST_CH,#CR? (0o023727 = "02" "37" "27": CMP @#abs,#imm?)
    b.emit(O('0001002'))                       # BNE +2
    b.emit(O('0000137'), addr_getc_wait)       # JMP @#getc_wait
    lbl_getc_chk = b.label()
    rom[br_not_lf] = O('0001000') | ((lbl_getc_chk - (br_not_lf + 1)) & 0o377)
    b.emit(O('0010037'), ODT_LAST_CH)          # MOV R0,@#ODT_LAST_CH
    patch_ret1 = b.patch_if_eq(O('0000015'))
    patch_ret2 = b.patch_if_eq(O('0000012'))
    patch_ret3 = b.patch_if_eq(O('0000053'))
    b.emit(O('0004737'), ADDR_PUTC)            # echo
    lbl_getc_ret = b.label()
    addr_getc_ret = b.addr(lbl_getc_ret)
    rom[patch_ret1] = addr_getc_ret
    rom[patch_ret2] = addr_getc_ret
    rom[patch_ret3] = addr_getc_ret
    b.emit(O('0000207'))                       # RTS PC

    # --- PRTOCT (0166600) ---
    b.w = (ADDR_PRTOCT - ROM_START) >> 1
    b.emit(O('0012705'), O('0000006'))         # MOV #6,R5
    b.emit(O('0005000'))                       # CLR R0
    b.emit(O('0006302'), O('0006100'))         # ASL R2; ROL R0
    b.emit(O('0062700'), O('0000060'))         # ADD #'0',R0
    b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0005305'))                       # DEC R5
    lbl_oct = b.label()
    b.emit(O('0005000'))                       # CLR R0
    b.emit(O('0006302'), O('0006100'))
    b.emit(O('0006302'), O('0006100'))
    b.emit(O('0006302'), O('0006100'))
    b.emit(O('0062700'), O('0000060'))
    b.emit(O('0004737'), ADDR_PUTC)
    b.emit(O('0077500') | (((b.w + 1) - lbl_oct) & 0o77))
    b.emit(O('0000207'))                       # RTS PC

    # --- banner data (0166700): "H1806VM2 ODT\r\n" ---
    b.w = (ADDR_BANNER - ROM_START) >> 1
    b.emit(O('0030510'))
    b.emit(O('0030070'))
    b.emit(O('0053066'))
    b.emit(O('0031115'))
    b.emit(O('0047440'))
    b.emit(O('0052104'))
    b.emit(O('0005015'))
    b.emit(O('0000000'))
    return b


def init_memory():
    ram = [0] * 2048
    def setw(addr, val):
        ram[addr >> 1] = val
    setw(O('0000000'), O('0165020')); setw(O('0000002'), O('0000600'))
    setw(O('0000004'), O('0165020')); setw(O('0000006'), O('0000600'))
    setw(O('0000010'), O('0165020')); setw(O('0000012'), O('0000600'))
    setw(O('0001000'), O('0105737')); setw(O('0001002'), O('0177564'))
    setw(O('0001004'), O('0100375'))
    setw(O('0001006'), O('0112737')); setw(O('0001010'), O('0000041'))
    setw(O('0001012'), O('0177566'))
    setw(O('0001014'), O('0000000'))
    return ram


if __name__ == '__main__':
    from pdp11 import Machine
    b = build()
    ram = init_memory()
    m = Machine()
    m.load_image(0, ram)
    m.load_image(ROM_START, b.rom)
    m.R[6] = 0            # invalid user SP -> default path
    m.R[7] = O('0165020')
    m.PSW = O('0000600')
    m.run(200000)
    out = bytes(m.tx_buffer)
    print('OUTPUT:', out)
    print('halted:', m.halted, 'PC=%06o' % m.R[7])
