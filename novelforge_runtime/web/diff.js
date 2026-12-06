(function(root){'use strict';
// Cap the Myers trace so very large inputs cannot exhaust memory (O((N+M)^2)).
// Beyond this, fall back to a linear block diff (common prefix/suffix + replace).
var MAX_MYERS_STEPS=4000;
function splitLines(text){var t=String(text==null?'':text).replace(/\r\n?/g,'\n');return t===''?[]:t.split('\n')}
function blockDiff(a,b){
  var n=a.length,m=b.length,start=0;
  while(start<n&&start<m&&a[start]===b[start])start++;
  var endA=n,endB=m;
  while(endA>start&&endB>start&&a[endA-1]===b[endB-1]){endA--;endB--}
  var out=[],i;
  for(i=0;i<start;i++)out.push({type:'equal',value:a[i]});
  for(i=start;i<endA;i++)out.push({type:'delete',value:a[i]});
  for(i=start;i<endB;i++)out.push({type:'insert',value:b[i]});
  for(i=endA;i<n;i++)out.push({type:'equal',value:a[i]});
  return out;
}
function diffLines(aText,bText){
  var a=splitLines(aText),b=splitLines(bText),n=a.length,m=b.length;
  if(n===0&&m===0)return [];
  if(n+m>MAX_MYERS_STEPS)return blockDiff(a,b);
  var v=new Map([[1,0]]),trace=[],d,k,x,y;
  for(d=0;d<=n+m;d++){
    trace.push(new Map(v));
    for(k=-d;k<=d;k+=2){
      if(k===-d||(k!==d&&(v.get(k-1)??-Infinity)<(v.get(k+1)??-Infinity)))x=v.get(k+1)??0;
      else x=(v.get(k-1)??0)+1;
      y=x-k;
      while(x<n&&y<m&&a[x]===b[y]){x++;y++}
      v.set(k,x);
      if(x>=n&&y>=m){
        var out=[],bx=n,by=m,depth,diag,prevDiag,px,py,prior;
        for(depth=trace.length-1;depth>0;depth--){
          prior=trace[depth];diag=bx-by;
          prevDiag=(diag===-depth||(diag!==depth&&(prior.get(diag-1)??-Infinity)<(prior.get(diag+1)??-Infinity)))?diag+1:diag-1;
          px=prior.get(prevDiag)??0;py=px-prevDiag;
          while(bx>px&&by>py){out.push({type:'equal',value:a[bx-1]});bx--;by--}
          if(bx===px){out.push({type:'insert',value:b[by-1]});by--}
          else{out.push({type:'delete',value:a[bx-1]});bx--}
        }
        while(bx>0&&by>0){out.push({type:'equal',value:a[bx-1]});bx--;by--}
        while(bx>0)out.push({type:'delete',value:a[--bx]});
        while(by>0)out.push({type:'insert',value:b[--by]});
        return out.reverse();
      }
    }
  }
  return [];
}
root.NovelForgeDiff={diffLines:diffLines};
})(typeof window!=='undefined'?window:globalThis);