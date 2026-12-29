       IDENTIFICATION DIVISION.
       PROGRAM-ID. LGWCNV01.
      *> Converts an LGW-1 record into the outbound interbank format.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       COPY LGWMSG.
       01  WS-RMT-MAX-LINES        PIC 9(2).
       01  WS-HANDLER-PGM          PIC X(8).
       01  WS-ROUTE-BIC            PIC X(11).
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM LOAD-CONFIG
           CALL 'LGWDUP03' USING LGW-MSG
           PERFORM MAP-PARTIES
           CALL 'LGWRMT02' USING LGW-MSG WS-RMT-MAX-LINES
           PERFORM ROUTE-MESSAGE
           CALL WS-HANDLER-PGM USING LGW-MSG
           GOBACK.
       LOAD-CONFIG.
      *> RMT_MAX_LINES and HANDLER_PGM come from lgw.ini plus the bank overlay.
           CALL 'LGWCFG00' USING 'RMT_MAX_LINES' WS-RMT-MAX-LINES
           CALL 'LGWCFG00' USING 'HANDLER_PGM' WS-HANDLER-PGM.
       MAP-PARTIES.
      *> Half-width kana are converted through the shared charset table.
           EXEC SQL
               SELECT TO_CHAR INTO :LGW-CREDITOR-NAME
               FROM T_CHARSET_MAP WHERE FROM_CHAR = :LGW-CREDITOR-NAME
           END-EXEC.
       ROUTE-MESSAGE.
           EXEC SQL
               SELECT ROUTE_BIC INTO :WS-ROUTE-BIC
               FROM T_BANK_ROUTING WHERE CURRENCY = :LGW-CURRENCY
           END-EXEC.
