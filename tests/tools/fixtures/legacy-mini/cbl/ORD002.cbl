       IDENTIFICATION DIVISION.
       PROGRAM-ID. ORD002.
      * 架空の見本。在庫の数を引き当てる。
       DATA DIVISION.
       WORKING-STORAGE SECTION.
           COPY STKREC.
       LINKAGE SECTION.
       01  LK-ITEM             PIC X(8).
       01  LK-QTY              PIC 9(5).
       PROCEDURE DIVISION USING LK-ITEM LK-QTY.
       MAIN-PARA.
           IF STK-ON-HAND >= LK-QTY
               SUBTRACT LK-QTY FROM STK-ON-HAND
           ELSE
               MOVE 'B' TO STK-STATUS
           END-IF
           GOBACK.
