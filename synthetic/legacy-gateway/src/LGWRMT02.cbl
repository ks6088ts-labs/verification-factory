       IDENTIFICATION DIVISION.
       PROGRAM-ID. LGWRMT02.
      *> Remittance assembly. Lines beyond WS-RMT-MAX-LINES are ignored.
      *> EDGE CASE: the outbound unstructured field holds 140 chars; banks with
      *> RMT_MAX_LINES > 4 can exceed it. The legacy system wrote the overflow to
      *> the continuation record (REC-TYPE 'C'); the new format has no such record.
       DATA DIVISION.
       LINKAGE SECTION.
       COPY LGWMSG.
       01  LK-MAX-LINES            PIC 9(2).
       PROCEDURE DIVISION USING LGW-MSG LK-MAX-LINES.
           PERFORM VARYING IDX FROM 1 BY 1 UNTIL IDX > LK-MAX-LINES
               STRING LGW-RMT-LINE(IDX) DELIMITED BY SIZE INTO WS-RMT-OUT
           END-PERFORM
           IF FUNCTION LENGTH(WS-RMT-OUT) > 140
               PERFORM WRITE-CONTINUATION-RECORD
           END-IF
           GOBACK.
