@ One A+D TX A channel for everything, AT-D878UVII PLUS FW 4.00.
@ Placed at 0x080963D8 (unused uC/OS-II queue code). FUN_xxxxxxxx are stock functions, resolved by link_patch.py.
    .syntax unified
    .cpu cortex-m4
    .thumb
    .text

    .equ MAIN_CH,      0x200003dc   @ pointer to the main channel record
    .equ ACTIVE_CH,    0x200003e4   @ pointer to the active channel record
    .equ REPORT_CH,    0x20004938   @ report channel record, active during the timed Digi GPS TX
    .equ MAIN_SIDE,    0x20008160
    .equ ACTIVE_SIDE,  0x20000cb8
    .equ WORK_MODE,    0x2000fb48   @ 3 = A+D TX A
    .equ LIVE,         0x20001220   @ 0 idle, 1 Digi, 2 Digi hold, 3 Ana
    .equ HOLD,         0x20001144   @ 10 ms steps until live = 2 ends
    .equ STACK_STATE,  0x20012778   @ 0 idle, 1 RX, 2 TX
    .equ CHIP_MODE,    0x2001277a   @ mode the baseband chip has confirmed: 0x10 mixed, 4 Digi
    .equ CALL_TYPE,    0x2001277c   @ 2 / 0x13 voice, 4 data, 0x23 Digi Call Tip
    .equ APP_TYPE,     0x2000f64c   @ the same for the message the app layer is handling
    .equ DATA_MODE,    0x2000fe50   @ 1 M-SMS, 2 H-SMS, 3 Digi GPS, 4 DMR Standard
    .equ SMS_FORMAT,   0x200081f7
    .equ DIGI_SENDING, 0x20000b89   @ not 0 while one of our own Digi sends is pending
    .equ RETRIES_LEFT, 0x20000b43
    .equ RETRY_TIMER,  0x20000b40   @ 0.1 s steps, stops at 1
    .equ RF_ON,        0x200001b1
    .equ PTT_DOWN,     0x20000902
    .equ QUEUE_LEN,    0x20000d00   @ commands waiting for the DMR stack
    .equ SCREEN,       0x20000951   @ 0 main screen, 13 menu
    .equ USB_WAITING,  0x20001354   @ length of the packet the USB interrupt has received, 0 = none (halfword)
    .equ PC_BUF,       0x2000d6e4   @ the USB task's request and reply buffer, 0x400 bytes
    .equ PC_BUF_END,   0x2000dae4
    .equ USB_DEV,      0x2000dae4   @ USB device context, the argument of the receive arm routine
    .equ RAM_SIZE,     0x18000
    .equ FLASH_BASE,   0x08000000
    .equ FLASH_SIZE,   0x00100000
    .equ IMAGE_START,  0x08004000
    .equ IMAGE_SIZE,   0x000e3640

@ P1a  int digi_send_allowed(void)      replaces 19 x BL FUN_0808521a
    .thumb_func
digi_send_allowed:
    ldr     r3, =MAIN_CH
    ldr     r3, [r3]
    ldrb    r3, [r3, #8]
    and     r3, r3, #3
    cmp     r3, #2                  @ A+D TX A?
    beq     1f
    b.w     FUN_0808521a            @ any other type: stock answer
1:  ldr     r3, =LIVE               @ refuse only while Ana voice is heard on the main side
    ldrb    r3, [r3]
    cmp     r3, #3
    bne     2f
    ldr     r3, =STACK_STATE
    ldrb    r3, [r3]
    cmp     r3, #1
    bne     2f
    ldr     r3, =MAIN_SIDE
    ldrb    r3, [r3]
    ldr     r2, =ACTIVE_SIDE
    ldrb    r2, [r2]
    cmp     r2, r3
    bne     2f
    movs    r0, #0
    bx      lr
2:  movs    r0, #1
    bx      lr

@ P1b  int hotkey_ready(void)           replaces BL FUN_080828b4 in the Digi Call Tip hot key
    .thumb_func
hotkey_ready:
    ldr     r3, =MAIN_CH
    ldr     r3, [r3]
    ldrb    r3, [r3, #8]
    and     r3, r3, #3
    cmp     r3, #2
    beq     1f
    b.w     FUN_080828b4
1:  movs    r0, #1
    bx      lr

@ P1c  int tx_start(int state, int type)    replaces BL FUN_0808944a in the command dequeue and in the delayed SMS ack, stack lock held
    .thumb_func
tx_start:
    cmp     r0, #2                  @ start a transmission?
    bne     9f
    ldr     r3, =WORK_MODE
    ldrb    r3, [r3]
    cmp     r3, #3                  @ on an A+D TX A channel?
    bne     9f
    cmp     r1, #7                  @ second ack of a received Digi SMS, 0.5 s after the first one
    bne     1f
    ldr     r3, =PTT_DOWN           @ never on top of our own Ana voice: the sender will repeat the SMS
    ldrb    r3, [r3]
    cbnz    r3, 3f
    ldr     r3, =RF_ON
    ldrb    r3, [r3]
    cbnz    r3, 3f
    b       2f
1:  cmp     r1, #0x23               @ Digi Call Tip
    beq     2f
    cmp     r1, #0x1a
    bhi     9f
    ldr     r3, =0x06600010         @ bit n = type n: 4 Digi SMS; 0x15 0x16 0x19 0x1a radio commands
    lsrs    r3, r1
    lsls    r3, r3, #31
    beq     9f
2:  push    {r0, r1, r4, lr}
    bl      FUN_080888ae            @ stock: live = 2 (Digi) with a 3 s hold
    pop.w   {r0, r1, r4, lr}
9:  b.w     FUN_0808944a
3:  movs    r0, #0
    bx      lr

@ P1e  void retry_due(void)             replaces BL FUN_08084d30 (repeat an unanswered Digi send) in the main loop
    .thumb_func
retry_due:
    ldr     r3, =WORK_MODE
    ldrb    r3, [r3]
    cmp     r3, #3
    bne     9f
    ldr     r3, =LIVE               @ Ana voice is being heard?
    ldrb    r3, [r3]
    cmp     r3, #3
    bne     9f
    ldr     r3, =STACK_STATE
    ldrb    r3, [r3]
    cmp     r3, #1
    bne     9f
    ldr     r3, =DIGI_SENDING
    ldrb    r3, [r3]
    cbz     r3, 9f
    ldr     r3, =RETRY_TIMER
    ldrh    r2, [r3]
    cmp     r2, #1                  @ a try is due
    bne     9f
    ldr     r2, =RETRIES_LEFT
    ldrb    r1, [r2]
    cmp     r1, #2                  @ the last one: stock reports the failure
    blo     9f
    subs    r1, #1                  @ use this try up without transmitting, next one in 7.5 s
    strb    r1, [r2]
    movs    r1, #75
    strh    r1, [r3]
    bx      lr
9:  b.w     FUN_08084d30

@ P1d  int burst_is_digi(void)          replaces BL FUN_080828b4 where the stack switches its own transmission off
@      int msg_is_digi(void)            replaces 2 x BL FUN_080828b4 in the message handler of the app layer
@      Stock asks "is the radio live Digi?", but live is already 0 once an SMS ack was loaded or received.
    .thumb_func
burst_is_digi:
    ldr     r2, =CALL_TYPE
    ldr     r3, =WORK_MODE
    ldrb    r3, [r3]
    cmp     r3, #3
    bne     1f
    ldrb    r3, [r2]
    cmp     r3, #7                  @ second ack of a Digi SMS, or
    it      ne
    cmpne   r3, #0x17               @ reply to a Digi Call Tip: nothing more to come,
    bne     1f
    ldr     r3, =HOLD               @ so listen for Ana voice again after 0.2 s instead of 3 s
    movs    r0, #20
    str     r0, [r3]
    b       1f
    .thumb_func
msg_is_digi:
    ldr     r2, =APP_TYPE
1:  ldr     r3, =ACTIVE_CH
    ldr     r3, [r3]
    ldrb    r3, [r3, #8]
    and     r3, r3, #3
    cmp     r3, #2
    bne     2f
    ldrb    r2, [r2]
    cmp     r2, #4                  @ 2 and 0x13 are voice, everything from 4 on is a Digi data message
    blo     2f
    cmp     r2, #0x13
    beq     2f
    movs    r0, #1
    bx      lr
2:  b.w     FUN_080828b4

@ P2   int rx_route(uint8_t *header)    replaces BL FUN_0808f02a in the frame handler, stack lock held
    .thumb_func
rx_route:
    push    {r4, lr}
    mov     r4, r0
    ldr     r3, =DIGI_SENDING       @ waiting for the answer to our own send: keep its mode
    ldrb    r3, [r3]
    cbnz    r3, 9f
    ldr     r3, =ACTIVE_CH
    ldr     r3, [r3]
    ldr     r2, =REPORT_CH
    cmp     r3, r2
    beq     9f
    ldrb    r0, [r4]
    and     r0, r0, #0x0f           @ DPF
    ldrb    r1, [r4, #1]
    lsrs    r1, r1, #4              @ SAP
    cmp     r0, #13                 @ short data
    beq     2f
    subs    r0, #2
    cmp     r0, #1
    bhi     9f                      @ neither unconfirmed (2) nor confirmed (3) data
    cmp     r1, #4                  @ IP data = Digi SMS
    beq     3f
    cmp     r1, #3                  @ AnyTone Digi GPS
    bne     9f
    ldrb    r3, [r3, #0x21]
    lsls    r3, r3, #26             @ bit 5: Digi APRS RX is on for this channel
    bpl     9f
    movs    r0, #3
    b       4f
2:  cmp     r1, #10                 @ Digi H-SMS
    bne     9f
3:  ldr     r3, =SMS_FORMAT         @ 0 1 2 3 -> data mode 1 2 4 4, as FUN_0808407a
    ldrb    r0, [r3]
    adds    r0, #1
    cmp     r0, #3
    it      hs
    movhs   r0, #4
4:  ldr     r3, =DATA_MODE
    ldrb    r1, [r3]
    cmp     r0, r1
    beq     9f
    strb    r0, [r3]
    movs    r0, #0x21
    bl      FUN_080882b2            @ stock: derive the parse flags and payload offset from the mode
9:  mov     r0, r4
    pop.w   {r4, lr}
    b.w     FUN_0808f02a

@ P3d  void ptt_first(void)             replaces BL FUN_08062958 in the PTT-down handler (key task, the main loop waits for it)
@      Stock ignores PTT while one of our own Digi sends is pending: up to 37 s, and for good when the answer comes while PTT is held.
    .thumb_func
ptt_first:
    push    {r4, lr}
    ldr     r3, =MAIN_CH
    ldr     r3, [r3]
    ldrb    r3, [r3, #8]
    and     r3, r3, #3
    cmp     r3, #2
    bne     9f
    ldr     r3, =DIGI_SENDING
    ldrb    r3, [r3]
    cbz     r3, 9f
    mov.w   r4, #300                @ 3 s at most
1:  ldr     r3, =QUEUE_LEN          @ let a burst that has started finish
    ldrb    r3, [r3]
    ldr     r2, =RF_ON
    ldrb    r2, [r2]
    orrs    r3, r2
    ldr     r2, =STACK_STATE
    ldrb    r2, [r2]
    cmp     r2, #2
    it      eq
    moveq   r3, #1
    cbz     r3, 2f
    movs    r0, #2
    bl      FUN_08097510            @ 10 ms
    subs    r4, #1
    bne     1b
2:  ldr     r3, =SCREEN
    ldrb    r3, [r3]
    cmp     r3, #13
    beq     3f
    bl      FUN_0805b6d2            @ stock: Exit key on the main screen
    b       9f
3:  bl      FUN_0805bfc4            @ stock: Exit key on the "Sending" page, keeps an unanswered Digi SMS as a draft
9:  pop.w   {r4, lr}
    b.w     FUN_08062958

@ P3a  int ptt_voice(void)              replaces 2 x BL FUN_080828b4 in the PTT handler
    .thumb_func
ptt_voice:
    push    {r4, lr}
    ldr     r3, =ACTIVE_CH
    ldr     r3, [r3]
    ldrb    r3, [r3, #8]
    and     r3, r3, #3
    cmp     r3, #2
    beq     1f
    pop.w   {r4, lr}
    b.w     FUN_080828b4
1:  mov.w   r4, #300                @ 3 s at most
2:  ldr     r3, =LIVE
    ldrb    r3, [r3]
    subs    r3, #1
    cmp     r3, #1
    bhi     8f                      @ 0 idle or 3 Ana
    ldr     r3, =STACK_STATE
    ldrb    r3, [r3]
    cmp     r3, #1                  @ a Digi signal is on air
    bne     3f
    ldr     r3, =CALL_TYPE
    ldrb    r3, [r3]
    cmp     r3, #2                  @ Digi voice: do not wait for it
    beq     3f
    cmp     r3, #0x13
    beq     3f
    subs    r4, #1
    beq     3f
    movs    r0, #2
    bl      FUN_08097510            @ 10 ms: let the Digi GPS or SMS burst finish
    b       2b
3:  bl      FUN_0808cd78            @ stock: live = 0
    movs    r0, #0x10
    bl      FUN_0805a424            @ stock: back to mixed, wait until the chip confirms (it gives up after 10 s)
    b       9f                      @ then talk in any case, as stock does
8:  ldr     r3, =CHIP_MODE          @ a cancelled Digi send leaves live = 0 with the chip still in Digi
    ldrb    r3, [r3]
    cmp     r3, #0x10
    bne     3b
9:  movs    r0, #0                  @ the PTT of an A+D TX A channel is always Ana voice
    pop     {r4, pc}

@ P3c  int ana_carrier(void)            replaces BL FUN_080828b4 where a carrier without Digi sync has lasted 0.36 s
@      Stock on a live = 1 or 2 channel closes the receiver once more and waits for the chip to report the carrier again.
    .thumb_func
ana_carrier:
    ldr     r3, =ACTIVE_CH
    ldr     r3, [r3]
    ldrb    r3, [r3, #8]
    and     r3, r3, #3
    cmp     r3, #2
    beq     1f
    b.w     FUN_080828b4
1:  ldr     r3, =LIVE
    movs    r0, #3                  @ Ana voice, as FUN_0808b18e sets it a moment later
    strb    r0, [r3]
    movs    r0, #0                  @ open the speaker now
    bx      lr

@ P3b  void rx_live(void)               replaces 2 x BL FUN_0808b0d4 in the receive handler, stack lock held
    .thumb_func
rx_live:
    ldr     r3, =WORK_MODE
    ldrb    r3, [r3]
    cmp     r3, #3
    bne     1f
    ldr     r3, =PTT_DOWN           @ a burst that starts while PTT is down must not turn the TX to Digi
    ldrb    r3, [r3]
    cbnz    r3, 2f
1:  b.w     FUN_0808b0d4
2:  bx      lr


    .ltorg

    .section .text.r14,"ax",%progbits

@ R14  Numeric quick jump in menus and option lists (highlight only, typed number top-left)
@      Replaces BL FUN_08010d3c at 0x08010f5c (pre-filter of ui_key_handler) and BL FUN_0803a3d0
@      at 0x0804251a (paint_menu call in ui_render).
    .equ MENU_TYPE,     0x20000b00
    .equ MENU_COUNT,    0x20000afc
    .equ MENU_CURSOR,   0x20000ad4
    .equ TIME_10MS,     0x20001154   @ 10 ms tick counter (tmr_10ms_soft_timers)
    .equ JUMP_TS,       0x20008232   @ 4-byte last key time; shares its bytes with the R16 state, which never runs in a menu
    .equ JUMP_NUM,      0x2000822f   @ 2-byte typed item number
    .equ JUMP_ACTIVE,   0x20008231   @ 1-byte display flag
    .equ JUMP_TEXT,     0x20008236   @ 5-byte decimal text
    .equ JUMP_MASK,     0x800601e5   @ full menu redraw mask as stock paints it

    .thumb_func
menu_jump_filter:
    push    {r4, lr}
    mov     r4, r0                  @ key code
    ldr     r3, =SCREEN
    ldrb    r3, [r3]
    cmp     r3, #0x0d
    bne     .Ljump_clear_state      @ not the menu: forget any old display state
    ldr     r3, =MENU_TYPE
    ldrb    r3, [r3]
    cmp     r3, #1
    beq     .Ljump_list
    cmp     r3, #2
    beq     .Ljump_list
    @ numeric/text entry or other menu widget: leave digits to stock
    ldr     r3, =JUMP_ACTIVE
    ldrb    r2, [r3]
    cmp     r2, #0
    beq.w   .Ljump_tail
    movs    r2, #0
    strb    r2, [r3]
    ldr     r3, =JUMP_NUM
    movs    r2, #0
    strh    r2, [r3]
    ldr     r0, =JUMP_MASK
    bl      FUN_08042828
    b       .Ljump_tail
.Ljump_list:
    cmp     r4, #1
    blo     .Ljump_nondigit
    cmp     r4, #10
    bhi     .Ljump_nondigit
    @ digit: check active and timeout (1.5 s = 150 ticks)
    ldr     r3, =JUMP_ACTIVE
    ldrb    r2, [r3]
    cmp     r2, #0
    beq.w   .Ljump_fresh
    ldr     r0, =TIME_10MS
    ldr     r0, [r0]
    ldr     r1, =JUMP_TS
    ldr     r1, [r1]
    subs    r0, r0, r1
    cmp     r0, #150
    bls     .Ljump_keep
.Ljump_fresh:
    ldr     r3, =JUMP_NUM
    movs    r0, #0
    strh    r0, [r3]
    ldr     r3, =JUMP_ACTIVE
    strb    r0, [r3]
.Ljump_keep:
    movs    r0, r4
    subs    r0, r0, #1              @ digit value: key1=0 ... key10=9
    ldr     r3, =JUMP_NUM
    ldrh    r1, [r3]                @ old number
    mov     r2, r1
    lsls    r1, r1, #3
    add     r1, r1, r2, lsl #1      @ old * 10
    adds    r1, r1, r0              @ new number
    cmp     r1, #0
    beq.w   .Ljump_ignore           @ 0 alone is not an item
    ldr     r2, =MENU_COUNT
    ldr     r2, [r2]
    cmp     r1, r2
    bls     .Ljump_ok               @ 1..count
    @ too large: if there was a multi-digit prefix, restart from this digit
    ldrh    r2, [r3]
    cmp     r2, #0
    beq.w   .Ljump_bad
    mov     r1, r0
    cmp     r1, #0
    beq.w   .Ljump_ignore
    ldr     r2, =MENU_COUNT
    ldr     r2, [r2]
    cmp     r1, r2
    bls     .Ljump_ok
.Ljump_bad:
    cmp     r1, #0
    beq     .Ljump_ignore
    ldr     r2, =MENU_COUNT
    ldr     r2, [r2]
    cmp     r2, #0
    beq.w   .Ljump_ignore
    mov     r1, r2                  @ out-of-range single digit: clamp to last item
.Ljump_ok:
    strh    r1, [r3]                @ store number
    ldr     r0, =TIME_10MS
    ldr     r0, [r0]
    ldr     r2, =JUMP_TS
    str     r0, [r2]
    ldr     r2, =JUMP_ACTIVE
    movs    r0, #1
    strb    r0, [r2]
    @ decimal ASCII into JUMP_TEXT (r1 = number, r0 = remaining, r2 = digit char, r3 = ptr)
    mov     r0, r1
    ldr     r3, =JUMP_TEXT
    movs    r2, #0x30
.Ljump_th:
    cmp     r0, #1000
    blo     .Ljump_th_done
    subs    r0, r0, #1000
    adds    r2, r2, #1
    b       .Ljump_th
.Ljump_th_done:
    strb    r2, [r3], #1
    movs    r2, #0x30
.Ljump_h:
    cmp     r0, #100
    blo     .Ljump_h_done
    subs    r0, r0, #100
    adds    r2, r2, #1
    b       .Ljump_h
.Ljump_h_done:
    strb    r2, [r3], #1
    movs    r2, #0x30
.Ljump_t:
    cmp     r0, #10
    blo     .Ljump_t_done
    subs    r0, r0, #10
    adds    r2, r2, #1
    b       .Ljump_t
.Ljump_t_done:
    strb    r2, [r3], #1
    adds    r0, r0, #0x30
    strb    r0, [r3], #1
    movs    r0, #0
    strb    r0, [r3]
    @ strip leading zeros from JUMP_TEXT: show "18" rather than "0018"
    ldr     r1, =JUMP_TEXT
    mov     r3, r1
.Ljump_trim:
    ldrb    r0, [r3]
    cmp     r0, #0x30
    bne     .Ljump_trim_copy
    ldrb    r0, [r3, #1]
    cmp     r0, #0
    beq     .Ljump_trim_copy
    adds    r3, r3, #1
    b       .Ljump_trim
.Ljump_trim_copy:
    cmp     r3, r1
    beq     .Ljump_trim_done
    ldrb    r0, [r3], #1
    strb    r0, [r1], #1
    cmp     r0, #0
    bne     .Ljump_trim_copy
.Ljump_trim_done:
    @ move cursor and refresh list
    ldr     r2, =JUMP_NUM
    ldrh    r0, [r2]
    subs    r0, r0, #1
    ldr     r2, =MENU_CURSOR
    str     r0, [r2]
    bl      FUN_08044b48
    ldr     r0, =JUMP_MASK
    bl      FUN_08042828
    movs    r0, #1
    pop     {r4, pc}
.Ljump_ignore:
    movs    r0, #1                  @ 0 or invalid: consume the digit, leave highlight
    pop     {r4, pc}
.Ljump_nondigit:
    ldr     r3, =JUMP_ACTIVE
    ldrb    r2, [r3]
    cmp     r2, #0
    beq.w   .Ljump_tail
    movs    r2, #0
    strb    r2, [r3]
    ldr     r3, =JUMP_NUM
    movs    r2, #0
    strh    r2, [r3]
    ldr     r0, =JUMP_MASK
    bl      FUN_08042828
    b       .Ljump_tail
.Ljump_clear_state:
    ldr     r3, =JUMP_ACTIVE
    ldrb    r2, [r3]
    cmp     r2, #0
    beq.w   .Ljump_tail
    movs    r2, #0
    strb    r2, [r3]
    ldr     r3, =JUMP_NUM
    movs    r2, #0
    strh    r2, [r3]
.Ljump_tail:
    mov     r0, r4
    pop     {r4, lr}
    b.w     FUN_08010d3c

    .thumb_func
paint_menu_jump:
    push    {r4, lr}
    bl      FUN_0803a3d0
    ldr     r3, =SCREEN
    ldrb    r3, [r3]
    cmp     r3, #0x0d
    bne     .Lpaint_done
    ldr     r3, =MENU_TYPE
    ldrb    r3, [r3]
    cmp     r3, #1
    beq     .Lpaint_num
    cmp     r3, #2
    bne     .Lpaint_done
.Lpaint_num:
    ldr     r3, =JUMP_ACTIVE
    ldrb    r3, [r3]
    cmp     r3, #0
    beq.w   .Lpaint_done
    ldr     r3, =0x2000094c
    movw    r2, #0xffff
    strh    r2, [r3]                @ white foreground
    movs    r2, #0
    strh    r2, [r3, #2]            @ black background
    sub     sp, #16
    movs    r0, #0x10
    str     r0, [sp]                @ font
    ldr     r0, =JUMP_TEXT
    str     r0, [sp, #4]            @ text
    movs    r0, #0
    str     r0, [sp, #8]            @ param7
    movs    r0, #0xff
    str     r0, [sp, #12]           @ param8
    movs    r0, #2                  @ x
    movs    r1, #1                  @ y
    movs    r2, #0x18               @ max width
    movs    r3, #0x10               @ height
    bl      FUN_0802c97c
    add     sp, #16
.Lpaint_done:
    pop     {r4, pc}

    .ltorg

    .section .text.r15,"ax",%progbits

@ R15  Long-press-only Monitor and Sub PTT: a PF key whose long function is Monitor or Sub PTT starts it when the
@      long-press timer fires (stock already does that) and this wrapper ends it on release. Stock pre-filter returns 1 for
@      the release after a long press, so the release never reaches the dispatch that could close Monitor.
@      Hooks the always-called FUN_08062958 call before the pre-filter (0x08010f54): close Monitor on the
@      release event, then run the stock function. Short presses still reach the stock short-function path.
    .equ KEY_EVENT,     0x200001b0
    .equ PF_DOWN,       0x20000922
    .equ PF_LONG_FIRED, 0x20000921
    .equ MONITOR_ON,    0x20000042
    .equ PF1_LONG,      0x20008175
    .equ PF2_LONG,      0x20008176
    .equ PF3_LONG,      0x20008177
    .equ MONITOR_FN,    18
    .equ SUBPTT_FN,     9

    .thumb_func
pf_long_release:
    push    {r4, lr}
    ldr     r3, =PF_DOWN
    ldrb    r3, [r3]
    cbnz    r3, 9f                  @ still held, not a release
    ldr     r3, =PF_LONG_FIRED
    ldrb    r3, [r3]
    cbz     r3, 9f                  @ not the release after a long press
    ldr     r3, =KEY_EVENT
    ldrb    r0, [r3]
    ldr     r3, =PF1_LONG
    cmp     r0, #0x15
    beq     1f
    ldr     r3, =PF2_LONG
    cmp     r0, #0x16
    beq     1f
    ldr     r3, =PF3_LONG
    cmp     r0, #0x17
    bne     9f
1:  ldrb    r3, [r3]
    cmp     r3, #SUBPTT_FN
    beq     2f
    cmp     r3, #MONITOR_FN
    bne     9f
    ldr     r3, =MONITOR_ON
    ldrb    r3, [r3]
    cbz     r3, 9f                  @ Monitor is not open
    bl      FUN_08013344            @ stock Monitor release: live voice off, redraw
    b       9f
2:  bl      FUN_08012dea            @ stock Sub PTT release: the long press started it, the release ends it
9:  pop     {r4, lr}
    b.w     FUN_08062958            @ stock function originally called at 0x08010f54

    .ltorg

    .section .rodata.r13,"a",%progbits

@ R13  Digit long-press shortcuts, radio-menu side. The key settings page grows from 11 to 21 rows: rows 11..20
@      are "Key Digit0 Long" .. "Key Digit9 Long", stored at DIGIT_LONG[0..9] and listed with the stock key
@      function labels (identity mapping: menu index = function id, the same as stock PF rows 1..3).
    .balign 4
r13_labels_en:
    .word 0x080e26a8, 0x080e385c, 0x080e387c, 0x080e389c, 0x080e386c, 0x080e388c
    .word 0x080e24f8, 0x080e2514, 0x080e2530, 0x080e2508, 0x080e2524
    .irp d,0,1,2,3,4,5,6,7,8,9
    .word r13_label\d
    .endr
r13_labels_cn:
    .word 0x080e5c4c, 0x080e5bfc, 0x080e5c1c, 0x080e5c3c, 0x080e5c0c, 0x080e5c2c
    .word 0x080e5bac, 0x080e5bcc, 0x080e5bec, 0x080e5bbc, 0x080e5bdc
    .irp d,0,1,2,3,4,5,6,7,8,9
    .word r13_label\d
    .endr
r13_titles:
    .irp d,0,1,2,3,4,5,6,7,8,9
    .word r13_title\d
    .endr
    .irp d,0,1,2,3,4,5,6,7,8,9
r13_label\d:
    .asciz "Key Digit\d Long"
r13_title\d:
    .asciz "Key Digit\d Long:"
    .endr

    .section .text.r13,"ax",%progbits

    .equ MENU_STATE,    0x20007f2c   @ words: page, category, sub-category, row, option
    .equ MENU_TITLE,    0x20000b28
    .equ MENU_LIST,     0x20000b24
    .equ MENU_REDRAW,   0x20000b19
    .equ MENU_AF4,      0x20000af4
    .equ MENU_LANG,     0x20008139
    .equ KEYFN_DESCS,   0x20000610   @ per-row option list descriptors
    .equ DIGIT_LONG,    0x20008225   @ 10 bytes: function id per digit
    .equ DIGIT_PAIR,    0x20008232   @ 8 bytes: {title, value} the stock readout paints on two lines; shares the R14 time and the R16 state
    .equ FIRST_ROW,     11

@ r0 = 1 when the key settings page is open
    .thumb_func
r13_on_keys:
    push    {lr}
    ldr     r1, =MENU_STATE
    ldr     r0, [r1]
    cmp     r0, #6
    bne     8f
    ldr     r0, [r1, #8]
    cmp     r0, #2
    bne     8f
    ldr     r0, [r1, #4]
    bl      FUN_080461e0            @ settings category, visible index to id
    cbnz    r0, 8f
    movs    r0, #1
    pop     {pc}
8:  movs    r0, #0
    pop     {pc}

@ void r13_build_options(row, level)  replaces BL FUN_0804c17c: the option list of a digit row
    .thumb_func
r13_build_options:
    push    {r4, r5, r6, lr}
    mov     r4, r0
    mov     r5, r1
    cmp     r5, #2
    bne     9f
    subs    r6, r4, #FIRST_ROW
    cmp     r6, #9
    bhi     9f
    bl      r13_on_keys
    cbz     r0, 9f
    movs    r0, #1                  @ PF1 short row: same list, the full function label array
    movs    r1, #2
    bl      FUN_0804c17c
    ldr     r0, =MENU_COUNT
    movs    r1, #55                 @ the two last pseudo functions stay hidden, as for PF1..3
    str     r1, [r0]
    ldr     r0, =MENU_AF4
    ldrb    r0, [r0]
    cmp     r0, #1
    bne     8f
    ldr     r1, =DIGIT_LONG
    ldrb    r1, [r1, r6]
    ldr     r0, =MENU_CURSOR
    str     r1, [r0]
8:  bl      FUN_08044b48            @ scroll top must follow the cursor, or the redraw masks leave the window
    pop     {r4, r5, r6, pc}
9:  mov     r0, r4
    mov     r1, r5
    pop     {r4, r5, r6, lr}
    b.w     FUN_0804c17c

@ void r13_commit(row, value, level)  replaces BL FUN_08050898
    .thumb_func
r13_commit:
    push    {r4, r5, r6, lr}
    mov     r4, r0
    mov     r5, r1
    mov     r6, r2
    cmp     r6, #2
    bne     9f
    subs    r3, r4, #FIRST_ROW
    cmp     r3, #9
    bhi     9f
    bl      r13_on_keys
    cbz     r0, 9f
    ldr     r3, =DIGIT_LONG
    subs    r4, #FIRST_ROW
    strb    r5, [r3, r4]
    pop     {r4, r5, r6, pc}
9:  mov     r0, r4
    mov     r1, r5
    mov     r2, r6
    pop     {r4, r5, r6, lr}
    b.w     FUN_08050898

@ void r13_menu_show(void)  replaces the pointer of menu node 35 (FUN_08050ed2): commit and readout of a digit row
    .thumb_func
r13_menu_show:
    push    {r4, lr}
    bl      r13_on_keys
    cbz     r0, 9f
    ldr     r0, =MENU_STATE
    ldr     r0, [r0, #12]
    uxtb    r0, r0
    bl      FUN_0804c01a            @ row
    subs    r4, r0, #FIRST_ROW
    cmp     r4, #9
    bhi     9f
    bl      FUN_08045124            @ stock prologue
    bl      FUN_08045c08
    movs    r0, #0
    ldr     r1, =0x20000ab4
    strb    r0, [r1]
    ldr     r1, =0x20000379
    strb    r0, [r1]
    ldr     r1, =MENU_CURSOR
    ldr     r0, [r1]
    uxtb    r0, r0                  @ selected function id
    ldr     r1, =DIGIT_LONG
    strb    r0, [r1, r4]
    ldr     r1, =KEYFN_DESCS
    ldr     r1, [r1, #4]            @ list descriptors of PF1 short
    ldr     r2, =MENU_LANG
    ldrb    r2, [r2]
    ldr     r1, [r1, r2, lsl #3]    @ label array of the language
    ldr     r1, [r1, r0, lsl #2]
    ldr     r2, =DIGIT_PAIR
    str     r1, [r2, #4]
    adr     r3, 1f
    ldr     r3, [r3]
    ldr     r3, [r3, r4, lsl #2]
    str     r3, [r2]
    ldr     r1, =MENU_LIST
    str     r2, [r1]
    ldr     r0, =0x441000
    bl      FUN_08045c32
    movs    r0, #1
    ldr     r1, =MENU_REDRAW
    strb    r0, [r1]
    bl      FUN_08045b42
    pop     {r4, pc}
9:  pop     {r4, lr}
    b.w     FUN_08050ed2
    .balign 4
1:  .word   r13_titles

    .ltorg

    .section .text.r13keys,"ax",%progbits

@ R13  Digit long-press shortcuts, key side. A digit with a function set in DIGIT_LONG is held back at the press:
@      the stock hold timer (1.2 s) either fires the held event, which the UI task turns into the function, or
@      the release posts the ordinary digit. A digit without a function is untouched.
    .equ KEY_OLD,       0x200008fc
    .equ KEY_NEW,       0x200008fd
    .equ KEY_OUT,       0x20000901
    .equ DIGI_SENDING,  0x20000b89
    .equ SEND_LOCK,     0x20000bc4
    .equ KEY_HELD,      0x20000904   @ 1 while the hold event is the one being delivered
    .equ KEY_HOLD_ON,   0x20000905
    .equ KEY_HOLD_TIME, 0x20000908   @ halfword, 10 ms ticks
    .equ KEY_FN_TABLE,  0x200001b4   @ function pointer per key function id
    .equ DIGIT_ARM,     0x20008224   @ key code of the digit being held back, 0 none
    .equ DIGIT_FIRED,   0x2000823e   @ 1 once the hold event went out
    .equ HOLD_TICKS,    0x78
    .equ KEY_KEY,       0x200001b0   @ code the UI key handler works on

@ replaces BL FUN_08028f50 (post key event) inside the scanner
    .thumb_func
r13_key_post:
    ldr     r0, =KEY_OUT
    ldrb    r0, [r0]
    subs    r1, r0, #1              @ digit value
    cmp     r1, #9
    bhi     9f
    cmp     r0, #1
    beq     9f                      @ key 0 already waits for its own hold
    ldr     r2, =KEY_OLD
    ldrb    r2, [r2]
    cbnz    r2, 9f                  @ not the press
    ldr     r2, =SCREEN
    ldrb    r2, [r2]
    cbz     r2, 1f
    cmp     r2, #9
    bne     9f
1:  ldr     r2, =DIGIT_LONG
    ldrb    r2, [r2, r1]
    cbz     r2, 9f                  @ no long function: post at once
    ldr     r2, =DIGIT_ARM
    strb    r0, [r2]
    movs    r3, #0
    ldr     r2, =DIGIT_FIRED
    strb    r3, [r2]
    movs    r3, #1
    ldr     r2, =KEY_HOLD_ON
    strb    r3, [r2]
    movs    r3, #HOLD_TICKS
    ldr     r2, =KEY_HOLD_TIME
    strh    r3, [r2]
    bx      lr
9:  b.w     FUN_08028f50

@ replaces BL FUN_0802975e in the keypad task
    .thumb_func
r13_scan:
    push    {r4, lr}
    bl      FUN_0802975e
    ldr     r4, =DIGIT_ARM
    ldrb    r0, [r4]
    cbz     r0, 9f
    ldr     r1, =KEY_NEW
    ldrb    r1, [r1]
    cmp     r1, r0
    bne     2f
    ldr     r2, =KEY_HELD
    ldrb    r2, [r2]
    cbz     r2, 9f
    movs    r3, #1                  @ the hold event went out
    ldr     r2, =DIGIT_FIRED
    strb    r3, [r2]
    b       9f
2:  ldr     r2, =DIGIT_FIRED        @ released (or replaced by another key)
    ldrb    r3, [r2]
    movs    r1, #0
    strb    r1, [r2]
    strb    r1, [r4]
    cbnz    r3, 3f
    ldr     r2, =KEY_OUT            @ a short press: the digit goes out now
    strb    r0, [r2]
    ldr     r2, =KEY_HELD
    strb    r1, [r2]
    bl      FUN_08028f50
    b       9f
3:  subs    r0, r0, #1              @ released after the hold: Monitor closes with the key
    ldr     r1, =DIGIT_LONG
    ldrb    r1, [r1, r0]
    cmp     r1, #MONITOR_FN
    bne     9f
    ldr     r1, =MONITOR_ON
    ldrb    r1, [r1]
    cbz     r1, 9f
    bl      FUN_08013344
9:  pop     {r4, pc}

@ int r13_key_filter(key)  replaces BL FUN_08010d3c in ui_key_handler: the hold event of a digit runs its function
    .thumb_func
r13_key_filter:
    push    {r4, lr}
    mov     r4, r0
    subs    r1, r0, #1
    cmp     r1, #9
    bhi     9f
    ldr     r2, =KEY_HELD
    ldrb    r2, [r2]
    cbz     r2, 9f
    ldr     r2, =SCREEN
    ldrb    r2, [r2]
    cbz     r2, 1f
    cmp     r2, #9
    bne     9f
1:  ldr     r2, =DIGIT_LONG
    ldrb    r3, [r2, r1]
    cbz     r3, 9f
    ldr     r2, =KEY_FN_TABLE
    ldr     r2, [r2, r3, lsl #2]
    cbz     r2, 9f
    blx     r2
    movs    r0, #1                  @ consumed
    pop     {r4, pc}
9:  mov     r0, r4
    pop     {r4, lr}
    b.w     menu_jump_filter

    .ltorg

    .section .text.r18,"ax",%progbits

@ R18  Roaming runs until it finds a channel; Exit, a knob turn or a held Up/Down (zone change) stop it with the
@      stock cancel path (state 4 restores the channel and returns to standby), as the stock long key 0x1c does.
    .equ ROAM_STATE,    0x20000c9d   @ 4 while a roam is running
    .equ UI_DONE,       0x20000066

@ int r18_roam_filter(key)  replaces BL FUN_08010d3c in ui_key_handler
    .thumb_func
r18_roam_filter:
    push    {r4, lr}
    mov     r4, r0
    ldr     r1, =ROAM_STATE
    ldrb    r1, [r1]
    cmp     r1, #4
    beq     3f
    ldr     r1, =DIGI_SENDING       @ a Digi call or message going out: Exit and the knob cancel it
    ldrb    r1, [r1]
    cbz     r1, 9f
    ldr     r1, =SEND_LOCK
    ldrh    r1, [r1]
    cbnz    r1, 9f
    cmp     r0, #0x0e
    beq     4f
    cmp     r0, #0x11
    beq     4f
    cmp     r0, #0x12
    bne     9f
4:  bl      FUN_0805b6d2            @ stock cancel of a Digi send, the one Exit runs on the main screen
    movs    r0, #1
    pop     {r4, pc}
3:  cmp     r0, #0x0e               @ Exit
    beq     1f
    cmp     r0, #0x11               @ knob
    beq     1f
    cmp     r0, #0x12
    beq     1f
    cmp     r0, #0x0f               @ Up or Down held: zone change
    beq     2f
    cmp     r0, #0x10
    bne     9f
2:  ldr     r1, =KEY_HELD
    ldrb    r1, [r1]
    cbz     r1, 9f
1:  bl      FUN_080655a0
    movs    r0, #5
    ldr     r1, =UI_DONE
    strb    r0, [r1]
    movs    r0, #1                  @ consumed
    pop     {r4, pc}
9:  mov     r0, r4
    pop     {r4, lr}
    b.w     r13_key_filter

    .ltorg

    .section .text.r17,"ax",%progbits

@ R17  New Chan. The stock flow asks for the number, the name and the zone, then for the Rx group list / talk
@      group (digital) and a confirmation before it saves. The zone is the one choice the user makes; this
@      module answers the steps after it with Select (the lists start on the current choice), so the channel
@      is saved with the defaults. When the flow is back at Chan Set, the new channel becomes the tuned
@      channel of the active side, in the zone it was saved to, so Chan Set edits it.
    .equ NC_STATE,      0x2000823f   @ 0 idle, 1 number prompt seen, 2 steps answered
    .equ MENU_DEPTH,    0x20000b30
    .equ ZONE_NAME_A,   0x20004e7c
    .equ ZONE_NAME_B,   0x20004e9c
    .equ NEW_ZONE,      0x20000b33
    .equ ACTIVE_SIDE,   0x20008160
    .equ ZONE_A,        0x20008153
    .equ ZONE_B,        0x20008154
    .equ INDEX_ACTIVE,  0x200003a4
    .equ INDEX_A,       0x200003a5
    .equ INDEX_B,       0x200003a6
    .equ COUNT_A,       0x200003f0
    .equ COUNT_B,       0x200003f1
    .equ LIST_A,        0x20003e94   @ channel number per position, halfwords
    .equ LIST_B,        0x20004088
    .equ RECORD_A,      0x200049b8
    .equ RECORD_B,      0x20004a38
    .equ NUMBER_PROMPT, 0x080a24e0   @ per language {label pointer, ...}: "Input Chan Num"

@ replaces BL FUN_08010f0a in the UI task: the stock key handler, then the answers to the New Chan steps
    .thumb_func
r17_ui_key:
    push    {r4, r5, lr}
    bl      FUN_08010f0a
    movs    r5, #12                 @ more than the steps there are
1:  bl      r17_step
    cbz     r0, 9f
    movs    r0, #0x0d
    ldr     r1, =KEY_KEY
    strb    r0, [r1]
    bl      FUN_08010f0a
    subs    r5, r5, #1
    bne     1b
9:  pop     {r4, r5, pc}

@ r0 = 1 when the next step of New Chan should be answered with Select
    .thumb_func
r17_step:
    push    {r4, lr}
    ldr     r4, =NC_STATE
    ldr     r1, =SCREEN
    ldrb    r1, [r1]
    cmp     r1, #0x0d
    bne     8f
    ldr     r1, =MENU_STATE
    ldr     r0, [r1]
    cmp     r0, #6
    bne     8f
    ldr     r0, [r1, #4]
    cmp     r0, #1                  @ Chan Set
    bne     8f
    ldr     r2, =MENU_DEPTH
    ldrb    r2, [r2]
    cmp     r2, #4
    beq     4f
    cmp     r2, #6
    beq     7f                      @ depth 6: the zone, chosen by hand
    bhi     6f
    cmp     r2, #3
    bhi     7f                      @ depth 5: the name, typed by hand
    @ back at the Chan Set list
    ldrb    r0, [r4]
    movs    r1, #0
    strb    r1, [r4]
    cmp     r0, #2
    bne     7f
    bl      r17_tune_new
    b       7f
4:  ldr     r0, =MENU_LIST          @ depth 4: the number prompt arms the flow
    ldr     r0, [r0]
    ldr     r1, =MENU_LANG
    ldrb    r1, [r1]
    ldr     r2, =NUMBER_PROMPT
    ldr     r2, [r2, r1, lsl #3]
    cmp     r0, r2
    bne     7f
    movs    r0, #1
    strb    r0, [r4]
    b       7f
6:  ldrb    r0, [r4]                @ depth 7 and deeper: answer the steps
    cbz     r0, 7f
    movs    r0, #2
    strb    r0, [r4]
    movs    r0, #1
    pop     {r4, pc}
8:  movs    r0, #0                  @ left the menu: forget the flow
    strb    r0, [r4]
7:  movs    r0, #0
    pop     {r4, pc}

    .ltorg

    .section .text.r17tune,"ax",%progbits

@ the saved channel becomes the tuned channel of the active side; that side moves to the zone it was saved to.
@ The save appends the channel to its zone, so it is the last position of that zone's list.
    .thumb_func
r17_tune_new:
    push    {r4, r5, r6, r7, lr}
    ldr     r0, =NEW_ZONE
    ldrb    r5, [r0]
    ldr     r0, =ACTIVE_SIDE
    ldrb    r6, [r0]
    cbnz    r6, 2f
    ldr     r7, =ZONE_A
    ldrb    r0, [r7]
    cmp     r0, r5
    beq     3f
    strb    r5, [r7]
    movs    r0, #0xff
    ldr     r1, =0x20000839
    strb    r0, [r1]
    ldr     r1, =0x20000408
    strb    r0, [r1]
    ldr     r1, =ZONE_NAME_A
    b       4f
2:  ldr     r7, =ZONE_B
    ldrb    r0, [r7]
    cmp     r0, r5
    beq     3f
    strb    r5, [r7]
    movs    r0, #0xff
    ldr     r1, =0x2000083a
    strb    r0, [r1]
    ldr     r1, =0x20000409
    strb    r0, [r1]
    ldr     r1, =ZONE_NAME_B
4:  mov     r0, r5
    bl      FUN_0802396c            @ zone name
    bl      FUN_08026f76            @ settings save
    mov     r0, r6
    bl      FUN_080182dc            @ load the zone of the side
3:  cbnz    r6, 5f
    ldr     r1, =COUNT_A
    ldr     r3, =LIST_A
    ldr     r7, =INDEX_A
    b       6f
5:  ldr     r1, =COUNT_B
    ldr     r3, =LIST_B
    ldr     r7, =INDEX_B
6:  ldrb    r2, [r1]
    cmp     r2, #0
    beq     9f
    subs    r1, r2, #1              @ last position
    ldrh    r4, [r3, r1, lsl #1]    @ its channel number
    strb    r1, [r7]
    ldr     r0, =INDEX_ACTIVE
    strb    r1, [r0]
    ldr     r1, =RECORD_A
    cbz     r6, 1f
    ldr     r1, =RECORD_B
1:  mov     r0, r4
    mov     r2, r6
    bl      FUN_080230ac
    bl      FUN_0806310a
    bl      FUN_08016112
9:  pop     {r4, r5, r6, r7, pc}

    .ltorg

    .section .text.r19fmt,"ax",%progbits

@ R19  Single-VFO standby: the two lower lines (y 0x4e and 0x5d) stay blank unless a digital call shows its info. When
@      they would be blank they show the channel: the simplex frequency, or RX and TX of a repeater, and the tone.
    .equ CHAN_PTR,      0x200003dc   @ pointer to the current channel record
    .equ TEXT_BUF,      0x20007638   @ scratch text the stock painters use
    .equ CTCSS_TENTHS,  0x0809f574   @ 51 CTCSS tones, 62.5 to 254.1 Hz, in 0.1 Hz

@ r0 = dest, r1 = value, r2 = minimum digits  ->  r0 = end
    .thumb_func
r19_put_dec:
    push    {r4, r5, lr}
    sub     sp, sp, #12
    movs    r4, #0
    movs    r5, #10
1:  udiv    r3, r1, r5
    mls     r12, r3, r5, r1
    add     r12, r12, #0x30
    strb    r12, [sp, r4]
    adds    r4, r4, #1
    mov     r1, r3
    cmp     r1, #0
    bne     1b
2:  cmp     r4, r2
    bhs     3f
    movs    r12, #0x30
    strb    r12, [sp, r4]
    adds    r4, r4, #1
    b       2b
3:  subs    r4, r4, #1
    ldrb    r12, [sp, r4]
    strb    r12, [r0], #1
    cmp     r4, #0
    bne     3b
    add     sp, sp, #12
    pop     {r4, r5, pc}

    .ltorg

    .section .text.r19freq,"ax",%progbits

@ r0 = dest, r1 = frequency in 10 Hz  ->  r0 = end        "145.50000"
    .thumb_func
r19_put_freq:
    push    {r4, r5, lr}
    mov     r4, r1
    ldr     r2, =100000
    udiv    r3, r4, r2
    mls     r5, r3, r2, r4
    mov     r1, r3
    movs    r2, #1
    bl      r19_put_dec
    movs    r3, #0x2e
    strb    r3, [r0], #1
    mov     r1, r5
    movs    r2, #5
    bl      r19_put_dec
    pop     {r4, r5, pc}

@ r0 = pointer to 4 BCD bytes, big endian  ->  r0 = value
    .thumb_func
r19_bcd:
    movs    r1, #0
    .rept 4
    ldrb    r2, [r0], #1
    movs    r3, #100
    mul     r1, r1, r3
    lsrs    r3, r2, #4
    and     r2, r2, #15
    add     r3, r3, r3, lsl #2
    add     r2, r2, r3, lsl #1
    add     r1, r1, r2
    .endr
    mov     r0, r1
    bx      lr

    .ltorg

    .section .text.r19tone,"ax",%progbits

@ r0 = dest, r1 = mode (1 CTCSS, 2 DCS), r2 = CTCSS index, r3 = DCS value  ->  r0 = end
    .thumb_func
r19_put_tone:
    push    {r4, r5, lr}
    cmp     r1, #2
    beq     5f
    cmp     r2, #51
    bhs     9f                      @ custom tone: nothing to show
    ldr     r12, =CTCSS_TENTHS
    ldr     r1, [r12, r2, lsl #2]
    movs    r5, #10
    udiv    r4, r1, r5
    mls     r5, r4, r5, r1          @ tenths digit
    mov     r1, r4
    movs    r2, #1
    bl      r19_put_dec
    movs    r1, #0x2e
    strb    r1, [r0], #1
    adds    r5, r5, #0x30
    strb    r5, [r0], #1
    b       9f
5:  movs    r1, #0x44               @ D
    strb    r1, [r0], #1
    ubfx    r4, r3, #0, #9
    lsrs    r5, r3, #9              @ 1 = inverted
    lsrs    r1, r4, #6              @ three octal digits
    add     r1, r1, #0x30
    strb    r1, [r0], #1
    lsrs    r1, r4, #3
    and     r1, r1, #7
    add     r1, r1, #0x30
    strb    r1, [r0], #1
    and     r1, r4, #7
    add     r1, r1, #0x30
    strb    r1, [r0], #1
    movs    r1, #0x4e               @ N
    cbz     r5, 6f
    movs    r1, #0x49               @ I
6:  strb    r1, [r0], #1
9:  pop     {r4, r5, pc}

@ r0 = dest, r1 = record  ->  r0 = end        "TR 88.5", "T D023N R 100.0", or nothing
    .thumb_func
r19_tone_text:
    push    {r4, r5, r6, r7, lr}
    mov     r4, r1
    mov     r7, r0
    ldrb    r5, [r4, #9]
    lsrs    r6, r5, #2
    and     r6, r6, #3              @ encode mode
    and     r5, r5, #3              @ decode mode
    cmp     r6, #0
    beq     3f
    cmp     r6, r5
    bne     2f
    @ same mode: same tone?
    ldrb    r0, [r4, #0x0a]
    ldrb    r1, [r4, #0x0b]
    cmp     r6, #2
    bne     1f
    ldrh    r0, [r4, #0x0c]
    ldrh    r1, [r4, #0x0e]
1:  cmp     r0, r1
    bne     2f
    mov     r0, r7
    movs    r1, #0x54               @ "TR "
    strb    r1, [r0], #1
    movs    r1, #0x52
    strb    r1, [r0], #1
    b       4f
2:  mov     r0, r7                  @ "T "
    movs    r1, #0x54
    strb    r1, [r0], #1
    movs    r1, #0x20
    strb    r1, [r0], #1
    mov     r1, r6
    ldrb    r2, [r4, #0x0a]
    ldrh    r3, [r4, #0x0c]
    bl      r19_put_tone
    cbz     r5, 8f
    movs    r1, #0x20               @ " R "
    strb    r1, [r0], #1
    movs    r1, #0x52
    strb    r1, [r0], #1
    movs    r1, #0x20
    strb    r1, [r0], #1
    mov     r1, r5
    ldrb    r2, [r4, #0x0b]
    ldrh    r3, [r4, #0x0e]
    bl      r19_put_tone
    b       8f
3:  cbz     r5, 8f                  @ no tone at all
    mov     r0, r7                  @ "R "
    movs    r1, #0x52
    strb    r1, [r0], #1
    movs    r1, #0x20
    strb    r1, [r0], #1
    mov     r1, r5
    ldrb    r2, [r4, #0x0b]
    ldrh    r3, [r4, #0x0e]
    bl      r19_put_tone
    b       8f
4:  movs    r1, #0x20
    strb    r1, [r0], #1
    mov     r1, r6
    ldrb    r2, [r4, #0x0a]
    ldrh    r3, [r4, #0x0c]
    bl      r19_put_tone
8:  pop     {r4, r5, r6, r7, pc}

    .ltorg

    .section .text.r19,"ax",%progbits

@ r0 = y, r1 = text: one centred line, as the stock painter draws them
    .thumb_func
r19_draw:
    push    {r4, lr}
    sub     sp, sp, #16
    str     r0, [sp]
    movs    r2, #0x0c
    str     r2, [sp, #4]
    str     r1, [sp, #8]
    mov     r1, r0
    movs    r0, #2
    movs    r2, #0x9b
    movs    r3, #0x0c
    bl      FUN_080305e2
    add     sp, sp, #16
    pop     {r4, pc}

@ void r19_lower_area(void)  replaces BL FUN_0803d28c in the standby painter
    .thumb_func
r19_lower_area:
    push    {r3, r4, r5, r6, r7, lr}
    ldr     r4, =CHAN_PTR
    ldr     r4, [r4]
    ldrb    r0, [r4, #8]
    ands    r0, r0, #3
    beq     1f                      @ analog: the stock code only clears the lines
    ldr     r0, =0x20000d2c
    ldrb    r0, [r0]
    cbz     r0, 1f
    ldr     r0, =0x20008181
    ldrb    r0, [r0]
    cbz     r0, 1f
    pop     {r3, r4, r5, r6, r7, lr}    @ call info of a digital call: the stock painter
    b.w     FUN_0803d28c
1:  ldr     r0, =0x20000958
    ldr     r0, [r0]
    ldr     r1, =0x50000
    tst     r0, r1
    beq     9f                      @ neither line is due
    ldr     r0, =0x20000990         @ stock text colour
    ldrh    r0, [r0]
    ldr     r1, =0x2000094c
    strh    r0, [r1]
    sub     sp, sp, #8
    movs    r0, #0
    str     r0, [sp]
    movs    r0, #2
    movs    r1, #0x4e
    movs    r2, #0x9c
    movs    r3, #0x68
    bl      FUN_0802b80e            @ clear both lines, as stock does
    add     sp, sp, #8
    mov     r0, r4
    bl      r19_bcd
    mov     r5, r0                  @ rx
    adds    r0, r4, #4
    bl      r19_bcd
    mov     r6, r0                  @ offset
    ldrb    r7, [r4, #8]
    lsrs    r7, r7, #6              @ 0 simplex, 1 plus, 2 minus
    cbz     r6, 2f
    cbz     r7, 2f
    ldr     r0, =TEXT_BUF           @ repeater: "RX 145.60000"
    movs    r1, #0x52
    strb    r1, [r0], #1
    movs    r1, #0x58
    strb    r1, [r0], #1
    movs    r1, #0x20
    strb    r1, [r0], #1
    mov     r1, r5
    bl      r19_put_freq
    movs    r1, #0
    strb    r1, [r0]
    movs    r0, #0x4e
    ldr     r1, =TEXT_BUF
    bl      r19_draw
    cmp     r7, #1
    ite     eq
    addeq   r6, r5, r6
    subne   r6, r5, r6              @ tx
    ldr     r0, =TEXT_BUF           @ "TX 145.00000 T 88.5"
    movs    r1, #0x54
    strb    r1, [r0], #1
    movs    r1, #0x58
    strb    r1, [r0], #1
    movs    r1, #0x20
    strb    r1, [r0], #1
    mov     r1, r6
    bl      r19_put_freq
    mov     r5, r0
    movs    r1, #0x20
    strb    r1, [r0], #1
    mov     r1, r4
    bl      r19_tone_text
    adds    r1, r5, #1
    cmp     r0, r1
    it      eq
    moveq   r0, r5                  @ no tone: drop the blank
    b       3f
2:  ldr     r0, =TEXT_BUF           @ simplex: the frequency, then the tone below
    mov     r1, r5
    bl      r19_put_freq
    movs    r1, #0
    strb    r1, [r0]
    movs    r0, #0x4e
    ldr     r1, =TEXT_BUF
    bl      r19_draw
    ldr     r0, =TEXT_BUF
    mov     r1, r4
    bl      r19_tone_text
3:  movs    r1, #0
    strb    r1, [r0]
    ldr     r1, =TEXT_BUF
    ldrb    r2, [r1]
    cbz     r2, 9f
    movs    r0, #0x5d
    bl      r19_draw
9:  pop     {r3, r4, r5, r6, r7, pc}

    .ltorg

    .section .text.r16,"ax",%progbits

@ R16  Tone decoder: Scan > Cdt Scan (and its PF key) listens on the current frequency, lets the baseband chip blind-detect
@      CTCSS then DCS in turn, and writes the tone it reports into the channel (RX decode and TX encode). A repeater then
@      moves to its input frequency and detects again, which sets the TX tone only. Stock state 3 stays the owner of the
@      screen, so Menu saves the channel and any other key restores it.
    .equ R16_STAGE,     0x20008232   @ 0 arm the chip, 1 listening, 2 finished
    .equ R16_KIND,      0x20008233   @ 0 CTCSS, 1 DCS
    .equ R16_PASS,      0x20008234   @ 0 channel frequency, 1 repeater input
    .equ R16_FLIPS,     0x20008235   @ detector switches in this pass
    .equ R16_T0,        0x20008236   @ word: 10 ms tick of the last arm
    .equ R16_FREQ,      0x2000823a   @ 4 BCD bytes: the channel's own RX frequency
    .equ CHIP_EVENTS,   0x200011c0
    .equ CHIP_REPORT,   0x2000f77a   @ sub-audio report: config byte, code
    .equ SUBAUDIO,      0x2000fb5e   @ sub-audio setting the chip is given: config byte, code, 6 more
    .equ CHIP_FLAGS,    0x20001212
    .equ CARRIER_MODE,  0x2000fbbd
    .equ FOUND,         0x20000c9c   @ stock: 1 once the scan has its answer
    .equ SCAN_DIR,      0x20000c9f
    .equ LISTEN_TICKS,  150          @ 1.5 s per detector
    .equ MAX_FLIPS,     8

@ the key function's "channel has a tone" test: any analog channel may be decoded
    .thumb_func
r16_gate:
    movs    r0, #1
    bx      lr

@ r0 = 0 CTCSS, 1 DCS: have the chip blind-detect and report the tone (config b4 blind, b3 auto polarity, b7 DCS)
    .thumb_func
r16_arm:
    push    {r4, lr}
    mov     r4, r0
    bl      FUN_08084c96
    ldr     r1, =SUBAUDIO
    movs    r0, #0x18
    cbz     r4, 1f
    orr     r0, r0, #0x80
1:  strb    r0, [r1]
    movs    r0, #1
    strb    r0, [r1, #1]
    movs    r0, #0
    strh    r0, [r1, #2]
    str     r0, [r1, #4]
    ldr     r2, =CHIP_FLAGS
    ldrb    r2, [r2]
    and     r4, r2, #8
    cbnz    r4, 2f
    movs    r0, #0
    bl      FUN_080864d8
2:  ldr     r0, =SUBAUDIO
    bl      FUN_08085f1e
    cbnz    r4, 3f
    ldr     r0, =CARRIER_MODE
    ldrb    r0, [r0]
    bl      FUN_080864d8
3:  bl      FUN_08084cb6
    pop     {r4, pc}

    .ltorg

    .section .text.r16bcd,"ax",%progbits

@ r0 = value, r1 = destination of 4 BCD bytes, big endian
    .thumb_func
r16_to_bcd:
    push    {r4, lr}
    adds    r1, r1, #4
    movs    r4, #100
    movs    r12, #10
    movs    r3, #4
1:  udiv    r2, r0, r4
    mls     r0, r2, r4, r0          @ r0 = two low digits, r2 = the rest
    udiv    r4, r0, r12             @ tens
    mls     r0, r4, r12, r0         @ units
    orr     r0, r0, r4, lsl #4
    strb    r0, [r1, #-1]!
    mov     r0, r2
    movs    r4, #100
    subs    r3, r3, #1
    bne     1b
    pop     {r4, pc}

@ r0 = config byte, r1 = code  ->  r0 = 1 when the channel took the tone
    .thumb_func
r16_store:
    push    {r4, lr}
    ldr     r4, =CHAN_PTR
    ldr     r4, [r4]
    ldr     r2, =R16_PASS
    ldrb    r2, [r2]                @ 1: only the TX tone
    ldrb    r3, [r4, #9]
    subs    r1, r1, #1              @ chip codes count from 1
    bmi     8f
    tst     r0, #0x80
    bne     5f
    cmp     r1, #51
    bhs     8f
    cbnz    r2, 1f
    and     r3, r3, #0xf0
    orr     r3, r3, #0x05
    strb    r1, [r4, #0x0b]
    b       2f
1:  and     r3, r3, #0xf3
    orr     r3, r3, #0x04
2:  strb    r1, [r4, #0x0a]
    b       7f
5:  cmp     r1, #512
    bhs     8f
    tst     r0, #0x20
    beq     6f
    orr     r1, r1, #0x200         @ inverted
6:
    cbnz    r2, 1f
    and     r3, r3, #0xf0
    orr     r3, r3, #0x0a
    strh    r1, [r4, #0x0e]
    b       2f
1:  and     r3, r3, #0xf3
    orr     r3, r3, #0x08
2:  strh    r1, [r4, #0x0c]
7:  strb    r3, [r4, #9]
    movs    r0, #1
    pop     {r4, pc}
8:  movs    r0, #0
    pop     {r4, pc}

    .ltorg

    .section .text.r16fin,"ax",%progbits

@ the record's RX frequency changed: tune it
    .thumb_func
r16_retune:
    push    {lr}
    bl      FUN_0806310a
    bl      FUN_08016112
    movw    r0, #0x1040
    bl      FUN_08042828
    pop     {pc}

@ the tone is set: put the channel's own frequency back and let stock wait for Menu (save) or any other key (restore)
    .thumb_func
r16_finish:
    push    {r4, lr}
    ldr     r4, =R16_PASS
    ldrb    r0, [r4]
    cbz     r0, 1f
    ldr     r0, =CHAN_PTR
    ldr     r0, [r0]
    ldr     r1, =R16_FREQ
    ldr     r1, [r1]
    str     r1, [r0]
1:  bl      r16_retune
    movs    r0, #2
    ldr     r1, =R16_STAGE
    strb    r0, [r1]
    movs    r0, #1
    ldr     r1, =FOUND
    strb    r0, [r1]
    pop     {r4, pc}


    .ltorg

    .section .text.r16input,"ax",%progbits

@ a repeater's output is done: listen on its input
    .thumb_func
r16_to_input:
    push    {r4, r5, lr}
    ldr     r4, =CHAN_PTR
    ldr     r4, [r4]
    ldr     r5, =R16_STAGE
    movs    r0, #0
    strb    r0, [r5]                @ arm again
    strb    r0, [r5, #3]            @ flips
    movs    r0, #1
    strb    r0, [r5, #2]            @ pass
    mov     r0, r4
    bl      r19_bcd
    mov     r5, r0                  @ RX in 10 Hz
    add     r0, r4, #4
    bl      r19_bcd                 @ offset
    ldrb    r1, [r4, #8]
    lsrs    r1, r1, #6
    cmp     r1, #2
    bne     1f
    subs    r0, r5, r0
    b       2f
1:  adds    r0, r5, r0
2:  mov     r1, r4
    bl      r16_to_bcd
    bl      r16_retune
    pop     {r4, r5, pc}

    .ltorg

    .section .text.r16tick,"ax",%progbits

@ replaces BL FUN_08064984: the stock Cdt Scan step, run every tick while the scan state is 3
    .thumb_func
r16_tick:
    push    {r4, r5, lr}
    ldr     r4, =R16_STAGE
    ldrb    r0, [r4]
    cmp     r0, #2
    beq     9f
    cbnz    r0, 2f
    ldrb    r0, [r4, #1]
    bl      r16_arm
    ldr     r0, =TIME_10MS
    ldr     r0, [r0]
    ldr     r1, =R16_T0
    str     r0, [r1]
    movs    r0, #1
    strb    r0, [r4]
    ldr     r1, =CHIP_EVENTS        @ a report from before the arm is not ours
    ldr     r0, [r1]
    bic     r0, r0, #0x10
    str     r0, [r1]
    b       9f
2:  ldr     r1, =CHIP_EVENTS
    ldr     r0, [r1]
    tst     r0, #0x10
    beq     5f
    bic     r0, r0, #0x10
    str     r0, [r1]
    ldr     r2, =CHIP_REPORT
    ldrb    r0, [r2]
    ldrb    r1, [r2, #1]
    tst     r0, #1                  @ found
    beq     5f
    tst     r0, #6                  @ a tail, not a tone
    bne     5f
    bl      r16_store
    cbz     r0, 5f
    ldrb    r0, [r4, #2]
    cbnz    r0, 4f
    ldr     r0, =CHAN_PTR
    ldr     r0, [r0]
    ldrb    r1, [r0, #8]
    lsrs    r1, r1, #6
    beq     4f                      @ simplex: done
    @ repeater: remember the channel's own RX frequency, then listen on the input
    ldr     r1, =R16_FREQ
    ldr     r2, [r0]
    str     r2, [r1]
    bl      r16_to_input
    b       9f
4:  bl      r16_finish
    b       9f
5:  ldr     r0, =TIME_10MS
    ldr     r0, [r0]
    ldr     r1, =R16_T0
    ldr     r1, [r1]
    subs    r0, r0, r1
    cmp     r0, #LISTEN_TICKS
    bls     9f
    ldrb    r0, [r4, #1]            @ next detector
    eor     r0, r0, #1
    strb    r0, [r4, #1]
    movs    r0, #0
    strb    r0, [r4]
    ldrb    r0, [r4, #3]
    adds    r0, r0, #1
    strb    r0, [r4, #3]
    cmp     r0, #MAX_FLIPS
    blo     9f
    ldrb    r0, [r4, #2]            @ nothing heard
    cbnz    r0, 6f
    movs    r0, #2                  @ channel unchanged: stock restore and leave the scan state
    strb    r0, [r4]
    movs    r0, #0
    bl      FUN_080641a4
    b       9f
6:  bl      r16_finish
9:  pop     {r4, r5, pc}

    .ltorg

    .section .text.r16start,"ax",%progbits

@ replaces BL FUN_08064042: start the tone decoder on an analog channel
    .thumb_func
r16_start:
    push    {r4, lr}
    ldr     r4, =CHAN_PTR
    ldr     r4, [r4]
    ldrb    r0, [r4, #8]
    and     r0, r0, #1              @ analog types are 0 and 2
    cbz     r0, 1f
    movs    r0, #2
    ldr     r1, =UI_DONE
    strb    r0, [r1]
    pop     {r4, pc}
1:  bl      FUN_080631de
    movs    r0, #3
    ldr     r1, =ROAM_STATE
    strb    r0, [r1]
    movs    r0, #1
    ldr     r1, =SCAN_DIR
    strb    r0, [r1]
    bl      FUN_08066f34
    movs    r0, #0
    ldr     r1, =R16_STAGE
    str     r0, [r1]
    bl      r16_retune
    movs    r0, #5
    bl      FUN_08097510
    bl      FUN_08063a82
    pop     {r4, pc}

    .ltorg

    .section .text.debug,"ax",%progbits

@ P4  void debug_step(void)             replaces BL FUN_08081162 in the USB task, which runs it every 10 ms
@     Answers three requests of the programming cable while the radio runs. It answers during TX too: the stock step does nothing then.
@       peek  D0 'd' n 00 addr32               reply D0 n 00 00 data[n] sum8       n 1..255, flash or RAM
@       poke  D1 'd' n 00 addr32 data[n]       reply D1 06                         n 1..56, RAM
@       call  D2 'd' 00 00 fn32 a0 a1 a2 a3    reply D2 06 00 00 r0 r1             fn inside the image
@     A request that breaks a rule gets D0 00 00 00, D1 15 or D2 15 00 00. Every other packet goes to the stock step untouched.
    .thumb_func
debug_step:
    push    {r4, r5, r6, lr}
    ldr     r4, =PC_BUF
    ldr     r0, =USB_WAITING
    ldrh    r5, [r0]                @ length of the packet that waits
    cmp     r5, #2
    blo     .Lstock                 @ none, or too short to be ours
    ldrb    r0, [r4, #1]
    cmp     r0, #0x64               @ 'd'
    bne     .Lstock
    ldrb    r1, [r4]
    subs    r1, r1, #0xd0           @ 0 peek, 1 poke, 2 call
    cmp     r1, #2
    bhi     .Lstock
    ldr     r0, =USB_WAITING        @ the packet is ours: take it, as the stock step does before it dispatches
    movs    r2, #0
    strh    r2, [r0]
    cmp     r1, #1
    blo     .Lpeek
    beq     .Lpoke

.Lcall:
    cmp     r5, #24
    bne     .Lcall_no
    ldr     r6, [r4, #4]            @ function
    ldr     r0, =IMAGE_START
    subs    r0, r6, r0
    ldr     r1, =IMAGE_SIZE
    cmp     r0, r1
    bhs     .Lcall_no               @ not inside the image
    ldr     r0, [r4, #8]
    ldr     r1, [r4, #12]
    ldr     r2, [r4, #16]
    ldr     r3, [r4, #20]
    orr     r6, r6, #1              @ Thumb
    blx     r6
    movw    r2, #0x06d2             @ D2 06 00 00 r0 r1
    str     r2, [r4]
    str     r0, [r4, #4]
    str     r1, [r4, #8]
    movs    r0, #12
    b       .Lsend
.Lcall_no:
    movw    r2, #0x15d2
    str     r2, [r4]
    movs    r0, #4
    b       .Lsend

.Lpoke:
    ldrb    r6, [r4, #2]            @ n
    subs    r0, r6, #1
    cmp     r0, #56
    bhs     .Lpoke_no               @ n is not 1..56
    adds    r0, r6, #8
    cmp     r0, r5
    bne     .Lpoke_no               @ the packet does not hold exactly n data bytes
    ldr     r0, [r4, #4]
    mov     r1, r6
    bl      dbg_range
    cmp     r0, #2
    bne     .Lpoke_no               @ RAM only, and not the packet buffer
    ldr     r0, [r4, #4]
    adds    r1, r4, #8
    cmp     r6, #4
    bne     1f
    tst     r0, #3
    bne     1f
    ldr     r2, [r1]                @ an aligned word goes in one store: a 32-bit variable is never half written
    str     r2, [r0]
    b       4f
1:  cmp     r6, #2
    bne     2f
    tst     r0, #1
    bne     2f
    ldrh    r2, [r1]
    strh    r2, [r0]
    b       4f
2:  mov     r3, r6
3:  ldrb    r2, [r1], #1
    strb    r2, [r0], #1
    subs    r3, r3, #1
    bne     3b
4:  movw    r2, #0x06d1             @ D1 06
    strh    r2, [r4]
    movs    r0, #2
    b       .Lsend
.Lpoke_no:
    movw    r2, #0x15d1
    strh    r2, [r4]
    movs    r0, #2
    b       .Lsend

.Lpeek:
    cmp     r5, #8
    bne     .Lpeek_no
    ldrb    r6, [r4, #2]            @ n
    cmp     r6, #0
    beq     .Lpeek_no
    ldr     r0, [r4, #4]
    mov     r1, r6
    bl      dbg_range
    cmp     r0, #0
    beq     .Lpeek_no
    ldr     r1, [r4, #4]            @ source
    adds    r2, r4, #4              @ the data starts where the address was
    adds    r0, r6, #0xd0           @ sum8 of D0 n 00 00 and the data
    mov     r3, r6
1:  ldrb    r5, [r1], #1
    strb    r5, [r2], #1
    adds    r0, r0, r5
    subs    r3, r3, #1
    bne     1b
    strb    r0, [r2]
    lsls    r1, r6, #8
    adds    r1, r1, #0xd0
    str     r1, [r4]                @ D0 n 00 00
    adds    r0, r6, #5
    b       .Lsend
.Lpeek_no:
    movs    r2, #0xd0               @ D0 00 00 00
    str     r2, [r4]
    movs    r0, #4

.Lsend:
    bl      FUN_0807cfea            @ r0 = length: the reply leaves from the packet buffer
    ldr     r0, =USB_DEV
    bl      FUN_0809843c            @ receive side ready for the next request
    pop     {r4, r5, r6, pc}
.Lstock:
    pop     {r4, r5, r6, lr}
    b.w     FUN_08081162

@     int dbg_range(addr r0, n r1)      2 = n bytes inside RAM but outside the packet buffer, 1 = inside flash, 0 = anything else
    .thumb_func
dbg_range:
    adds    r2, r0, r1              @ end
    bcs     3f                      @ wraps around the address space
    ldr     r3, =0x20000000
    subs    r1, r0, r3
    cmp     r1, #RAM_SIZE
    bhs     2f                      @ not RAM
    subs    r2, r2, r3
    cmp     r2, #RAM_SIZE
    bhi     3f                      @ runs past the end of RAM
    ldr     r3, =PC_BUF - 0x20000000
    cmp     r2, r3
    bls     1f                      @ ends before the packet buffer
    ldr     r3, =PC_BUF_END - 0x20000000
    cmp     r1, r3
    blo     3f                      @ overlaps it
1:  movs    r0, #2
    bx      lr
2:  ldr     r3, =FLASH_BASE
    subs    r1, r0, r3
    subs    r2, r2, r3
    ldr     r3, =FLASH_SIZE
    cmp     r1, r3
    bhs     3f
    cmp     r2, r3
    bhi     3f
    movs    r0, #1
    bx      lr
3:  movs    r0, #0
    bx      lr

    .ltorg

    .section .text.r22,"ax",%progbits

@ R22  Contact options open on Select Contact. The option lists read Select, View, Edit (, Del), so OK OK on a contact
@      puts it on the channel. The stock handlers keep their numbers: the row chosen is stored as the stock row
@      (0 -> 2, 1 -> 0, 2 -> 1, 3 -> 3). Called at 0x0804CB00 in place of `ldrb r0, [r0, #12]; ldr r1, =0x20000b4d`.
    .equ CONTACT_ROW,   0x20000b4d   @ the stock row the option screen acts on: 0 View, 1 Edit, 2 Select, 3 Del

@ r0 = MENU_STATE -> r0 = stock row, r1 = CONTACT_ROW
    .thumb_func
r22_contact_row:
    ldrb    r0, [r0, #12]           @ the row shown: 0 Select, 1 View, 2 Edit, 3 Del
    cbz     r0, 1f
    cmp     r0, #3
    it      lo
    sublo   r0, r0, #1
    b       2f
1:  movs    r0, #2
2:  ldr     r1, =CONTACT_ROW
    bx      lr

    .ltorg
