// Pre-analysis: RAM block, vector-table functions, aggressive Thumb code finder.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.mem.Memory;

public class Prep extends GhidraScript {
    @Override
    public void run() throws Exception {
        Memory mem = currentProgram.getMemory();
        Address ram = toAddr(0x20000000L);
        if (mem.getBlock(ram) == null) {
            mem.createUninitializedBlock("SRAM", ram, 0x18000, false).setWrite(true);
        }
        Address base = toAddr(0x08004000L);
        long end = 0x08004000L + mem.getBlock(base).getSize();
        createLabel(base, "vector_table", true);
        for (int i = 1; i < 0x130 / 4; i++) {
            Address slot = base.add(i * 4L);
            long v = getInt(slot) & 0xffffffffL;
            createDWord(slot);
            if ((v & 1) == 1 && v > 0x08004000L && v < end) {
                Address fn = toAddr(v & ~1L);
                disassemble(fn);
                createFunction(fn, i == 1 ? "Reset_Handler" : String.format("vec_%02d_%08x", i, v & ~1L));
            }
        }
        setAnalysisOption(currentProgram, "ARM Aggressive Instruction Finder", "true");
        println("prep done, image end " + Long.toHexString(end));
    }
}
