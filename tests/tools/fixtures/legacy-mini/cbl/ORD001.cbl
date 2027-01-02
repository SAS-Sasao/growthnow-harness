       IDENTIFICATION DIVISION.
       PROGRAM-ID. ORD001.
      * 架空の見本。受注の 1 件を読み、金額を計算して在庫を引き当てる。
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ORDER-FILE ASSIGN TO ORDERF.
       DATA DIVISION.
       FILE SECTION.
       FD  ORDER-FILE.
           COPY ORDREC.
       WORKING-STORAGE SECTION.
       01  WS-EOF              PIC X      VALUE 'N'.
       01  WS-AMOUNT           PIC 9(9)   VALUE 0.
       01  WS-TAX              PIC 9(9)   VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT ORDER-FILE
           PERFORM UNTIL WS-EOF = 'Y'
               READ ORDER-FILE
                   AT END MOVE 'Y' TO WS-EOF
               END-READ
               IF WS-EOF = 'N'
                   COMPUTE WS-AMOUNT = ORD-QTY * ORD-PRICE
                   IF WS-AMOUNT >= 100000
                       SUBTRACT 1000 FROM WS-AMOUNT
                   END-IF
                   CALL 'TAXCALC' USING WS-AMOUNT WS-TAX
                   CALL 'ORD002' USING ORD-ITEM ORD-QTY
               END-IF
           END-PERFORM
           CLOSE ORDER-FILE
           STOP RUN.
