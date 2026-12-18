    /* Discount a 45+45 corner only when it changes axis. A return
       to the previous heading is an offset jog, not a corner. */
    int extra=(k&1)?(run<=cap?7:price):(((k==0||k==4)==(p>=A))?1:0);
    int fee=0;
    if(change){
     int span=C[p].run;
     int elbow=!(k&1)&&prior&&prior!=off[k];
     fee=elbow?14:98;
     if(span<((k&1)?4:cap))fee+=48;
     if(prior==off[k] && span<=10)fee+=95;
    }
    int v=g+10+(k%2)*4+extra+fee;

