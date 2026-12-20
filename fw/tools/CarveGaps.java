// Create functions at Thumb PUSH {..,LR} prologues that no function covers yet, across [start,end).
// args: <startHex> <endHex> <outFile>  (outFile lists the entry points created)
import ghidra.app.script.GhidraScript;
import ghidra.app.cmd.disassemble.ArmDisassembleCommand;
import ghidra.app.cmd.function.CreateFunctionCmd;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import java.io.*;

public class CarveGaps extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        AddressSpace sp = currentProgram.getAddressFactory().getDefaultAddressSpace();
        long s = Long.parseLong(a[0], 16), e = Long.parseLong(a[1], 16);
        Memory mem = currentProgram.getMemory();
        Listing lst = currentProgram.getListing();
        int made = 0;
        try (PrintWriter w = new PrintWriter(new FileWriter(a[2]))) {
            for (long p = s; p < e; p += 2) {
                Address ad = sp.getAddress(p);
                int h = mem.getShort(ad) & 0xffff;
                boolean push16 = (h & 0xff00) == 0xb500;
                boolean push32 = h == 0xe92d && ((mem.getShort(sp.getAddress(p + 2)) & 0x4000) != 0);
                if (!push16 && !push32) continue;
                if (lst.getFunctionContaining(ad) != null) continue;
                Data d = lst.getDefinedDataContaining(ad);
                if (d != null) continue;
                if (lst.getInstructionContaining(ad) == null) {
                    ArmDisassembleCommand dc = new ArmDisassembleCommand(ad, null, true);
                    dc.applyTo(currentProgram, monitor);
                }
                if (lst.getInstructionAt(ad) == null) continue;
                CreateFunctionCmd cf = new CreateFunctionCmd(ad);
                if (cf.applyTo(currentProgram, monitor) && lst.getFunctionAt(ad) != null) {
                    made++;
                    w.println(ad + " size=" + lst.getFunctionAt(ad).getBody().getNumAddresses());
                }
            }
        }
        println("carved " + made);
    }
}
