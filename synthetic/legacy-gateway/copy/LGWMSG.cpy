      *> LGWMSG - LGW-1 customer credit transfer record (synthetic)
       01  LGW-MSG.
           05  LGW-MSG-TYPE          PIC X(4).
           05  LGW-SENDER-REF        PIC X(20).
           05  LGW-E2E-REF           PIC X(35).
           05  LGW-TXN-ID            PIC X(35).
           05  LGW-UETR              PIC X(36).
           05  LGW-VALUE-DATE        PIC 9(8).
           05  LGW-AMOUNT-MINOR      PIC S9(15) COMP-3.
           05  LGW-CURRENCY          PIC X(3).
           05  LGW-DEBTOR-NAME       PIC X(70).
           05  LGW-CREDITOR-NAME     PIC X(70).
           05  LGW-RMT-LINE          PIC X(35) OCCURS 6 TIMES.
           05  LGW-CHARGE-CODE       PIC X(3).
