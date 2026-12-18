"""Recreate the four archived B10 search budgets and objective variants."""
from run import edit

def apply(s,profile):
    if profile==5:return s
    if profile not in (2,3,4):raise ValueError(profile)
    def choose(a,b,c):return str((a,b,c)[profile-2])
    for old,new in [
        ('span[6]*106','span[6]*'+choose(100,106,120)),
        ('1600000.',choose(665000,900000,1140000)+'.'),
        ('a.s*605-a.t*295','a.s*'+choose(465,690,910)+'-a.t*'+choose(330,330,435)),
        ('base.s+3','base.s+'+choose(2,1,2)),('base.t+3','base.t+'+choose(2,1,2)),
        ('base.diag+320','base.diag+'+choose(175,175,250)),
        ('-380*base.length','-'+choose(100,100,270)+'*base.length'),
        ('randomize=rand()%3','randomize=rand()%4'),
        ('lo=63+rand()%76;hi=152+rand()%128;',choose('lo=55+rand()%50;hi=217+rand()%84;',
             'lo=55+rand()%50;hi=235+rand()%63;','lo=57+rand()%49;hi=158+rand()%133;')),
        ('7000:29000',choose('6000:18500','4500:12800','4500:12800')),
        ('650-round%650)*5','650-round%650)*'+choose(3,2,3)),
    ]:s=edit(s,old,new)
    if profile<4:s=edit(s,'lo=76+rand()%29;hi=147+rand()%58;', 'lo=95+rand()%45;hi=194+rand()%45;')
    if profile==2:
        s=edit(s,'a.paired*236+a.align*85','a.paired*205+a.align*110')
        s=edit(s,'base.length+2400','base.length+4400')
        s=edit(s,'if(i==0&&round%5','if(i==0&&round%3')
        s=s[:s.index('/* Re-route just')]+s[s.index('/* A single transaction'):]
        s=s[:s.index('if(m==1&&round%4==1)')]+s[s.index('if(assign(m,round))'):]
    else:
        s=edit(s,'int end=dir>0?k:k-best;', 'int start=dir>0?k-best:k,end=dir>0?k:k-best;')
        s=edit(s,'m==1&&round%4==1','m==1&&round%'+choose(0,3,2))
    return s

