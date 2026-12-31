       IDENTIFICATION DIVISION.
       PROGRAM-ID. LGWCFG00.
      *> Reads key=value pairs from lgw.ini, then the bank overlay (bank overlay wins).
       PROCEDURE DIVISION USING LK-KEY LK-VALUE.
           CALL 'CBL_READ_INI' USING 'config/lgw.ini' LK-KEY LK-VALUE
           GOBACK.
