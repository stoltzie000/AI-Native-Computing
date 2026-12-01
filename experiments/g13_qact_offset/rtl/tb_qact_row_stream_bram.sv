`timescale 1ns/1ps
module tb_qact_row_stream_bram #(parameter PRODUCT_PIPE=0);
    reg clk=0, rst_n=0, input_valid=0, output_ready=0;
    always #5 clk=!clk;
    reg [31:0] input_data=0;
    wire input_ready, output_valid, output_last, row_done;
    wire [7:0] output_data;
    wire [1:0] output_kind;
    qact_row_stream_bram #(.PRODUCT_PIPE(PRODUCT_PIPE)) dut(.*);

    reg [31:0] activations[0:2047], scales[0:31];
    reg [7:0] codes[0:2047], offsets[0:255];
    reg held=0, held_last;
    reg [7:0] held_data;
    reg [1:0] held_kind;
    integer cycle=0;
    string folder;

    always @(posedge clk) begin
        if (!rst_n) begin
            held <= 0;
            cycle <= 0;
        end else begin
            cycle <= cycle + 1;
            if (held && (output_valid !== 1 || output_data !== held_data ||
                         output_kind !== held_kind || output_last !== held_last))
                $fatal(1,"QACT output changed while stalled");
            held <= output_valid && !output_ready;
            held_data <= output_data;
            held_kind <= output_kind;
            held_last <= output_last;
        end
    end

    task automatic reset_row;
        begin
            @(negedge clk); rst_n=0; input_valid=0; output_ready=0;
            repeat(3) @(posedge clk);
            @(negedge clk); rst_n=1;
        end
    endtask

    task automatic run_row(input integer inject_stalls);
        integer sent, received, ticks, run_length, max_run, stalls;
        reg [7:0] expected_byte;
        reg [1:0] expected_kind;
        reg expected_last;
        begin
            sent=0; received=0; ticks=0; run_length=0; max_run=0; stalls=0;
            while (sent < 64) begin
                @(negedge clk);
                input_valid=1;
                input_data=activations[sent];
                output_ready=0;
                #1;
                if (input_ready !== 1) $fatal(1,"row input blocked sent=%0d",sent);
                @(posedge clk); #1;
                sent=sent+1;
            end
            @(negedge clk); input_valid=0;
            while (received < 76) begin
                output_ready = !inject_stalls || ((ticks%7 != 1) && (ticks%7 != 4));
                #1;
                if (output_valid) begin
                    if (received < 64) begin
                        expected_byte=codes[received]; expected_kind=0; expected_last=0;
                    end else if (received < 72) begin
                        expected_byte=offsets[received-64]; expected_kind=1; expected_last=0;
                    end else begin
                        expected_byte=scales[0][(received-72)*8+:8];
                        expected_kind=2; expected_last=(received==75);
                    end
                    if (output_data !== expected_byte || output_kind !== expected_kind ||
                        output_last !== expected_last)
                        $fatal(1,"QACT row output=%0d kind=%0d data=%02x expected_kind=%0d data=%02x",
                               received,output_kind,output_data,expected_kind,expected_byte);
                    if (output_ready) begin
                        received=received+1;
                        run_length=run_length+1;
                        if (run_length>max_run) max_run=run_length;
                    end else begin
                        stalls=stalls+1;
                        run_length=0;
                    end
                end else run_length=0;
                @(posedge clk); #1;
                ticks=ticks+1;
                if (ticks>1000) $fatal(1,"QACT row timeout");
            end
            output_ready=0;
            if (inject_stalls && stalls==0) $fatal(1,"backpressure not exercised");
            if (!inject_stalls && max_run<64)
                $fatal(1,"QACT did not sustain one transfer/cycle: max_run=%0d",max_run);
            if (dut.row_done !== 1) begin
                @(posedge clk); #1;
                if (dut.row_done !== 1) $fatal(1,"row_done missing");
            end
            $display("PASS_QACT_ROW_PIPE mode=%0d stalls=%0d max_consecutive=%0d",inject_stalls,stalls,max_run);
        end
    endtask

    initial begin
        if (!$value$plusargs("folder=%s",folder)) $fatal(1,"fixture folder required");
        $readmemh({folder,"/stream/x.hex"},activations);
        $readmemh({folder,"/stream/q.hex"},codes);
        $readmemh({folder,"/stream/d.hex"},offsets);
        $readmemh({folder,"/stream/scale.hex"},scales);
        reset_row();
        run_row(0);
        reset_row();
        run_row(1);
        $finish;
    end
    initial begin #1000000; $fatal(1,"global watchdog"); end
endmodule
