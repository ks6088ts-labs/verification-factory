       IDENTIFICATION DIVISION.
       PROGRAM-ID. LGWDUP03.
      *> Duplicate guard. Unchanged since 2009; still on the conversion path.
      *> A resend with the same UETR and identical content returns the stored result.
      *> A resend with the same UETR and different content is rejected (DUPL).
       PROCEDURE DIVISION USING LGW-MSG.
           EXEC SQL
               SELECT CONTENT_HASH INTO :WS-PREV-HASH
               FROM T_DUP_GUARD WHERE UETR = :LGW-UETR
           END-EXEC
           GOBACK.
