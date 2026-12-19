(function(root){'use strict';
// Cap the Myers trace so very large inputs cannot exhaust memory (O((N+M)^2)).
// Beyond this, fall back to a linear block diff (common prefix/suffix + replace).
var MAX_MYERS_STEPS=4000;
// Phase 7 slice 6 (п. 335): token-level (word/space/punctuation) diff inside
// changed lines, built on the same Myers core. Capped separately so a huge
// single line cannot blow up the trace; beyond the cap (or for long unspaced
// CJK runs, where one giant "word" token carries no signal) the rich diff
// falls back to plain line-level parts.
var MAX_TOKEN_STEPS=2000;
var MAX_TOKEN_LEN=48;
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
// Shared trace Myers over item arrays (equality-compared). Callers own the
// size cap and the oversized-input fallback.
function myersDiff(a,b){
  var n=a.length,m=b.length;
  if(n===0&&m===0)return [];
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
function diffLines(aText,bText){
  var a=splitLines(aText),b=splitLines(bText);
  if(a.length===0&&b.length===0)return [];
  if(a.length+b.length>MAX_MYERS_STEPS)return blockDiff(a,b);
  return myersDiff(a,b);
}
// --- Token level -----------------------------------------------------------
// Tokens: Unicode word/number runs, whitespace runs, punctuation runs. The
// three classes cover every code point, so tokenize(text).join('')===text
// always (reconstruction invariant). Unicode property escapes need ES2018
// (Chrome 64+/Firefox 115+/Safari 16+ OK); feature-detect once and degrade
// to an ASCII word split where unavailable.
var TOKEN_RE=null,CJK_RE=null;
try{TOKEN_RE=new RegExp('[\\p{L}\\p{M}\\p{N}_]+|\\s+|[^\\s\\p{L}\\p{M}\\p{N}_]+','gu');}catch(e){TOKEN_RE=null;}
if(!TOKEN_RE)TOKEN_RE=/[A-Za-z0-9_]+|\s+|[^\sA-Za-z0-9_]+/g;
try{CJK_RE=new RegExp('[\\p{Script=Han}\\p{Script=Hiragana}\\p{Script=Katakana}\\p{Script=Hangul}]','u');}catch(e){CJK_RE=null;}
function tokenize(text){
  var t=String(text==null?'':text);
  if(!t)return [];
  TOKEN_RE.lastIndex=0;
  return t.match(TOKEN_RE)||[];
}
function diffTokens(aText,bText){
  var a=tokenize(aText),b=tokenize(bText),i,tok;
  var fallback=a.length+b.length>MAX_TOKEN_STEPS;
  if(!fallback&&CJK_RE){
    // An unspaced CJK run tokenizes as one huge word: word-diffing it only
    // yields a whole-run replace, so fall back to line-level parts instead.
    for(i=0;i<a.length&&!fallback;i++){tok=a[i];if(tok.length>MAX_TOKEN_LEN&&CJK_RE.test(tok))fallback=true;}
    for(i=0;i<b.length&&!fallback;i++){tok=b[i];if(tok.length>MAX_TOKEN_LEN&&CJK_RE.test(tok))fallback=true;}
  }
  if(fallback){
    var out=[];
    for(i=0;i<a.length;i++)out.push({type:'delete',value:a[i]});
    for(i=0;i<b.length;i++)out.push({type:'insert',value:b[i]});
    return {ops:out,tokenized:false};
  }
  return {ops:myersDiff(a,b),tokenized:true};
}
// Rich segments for Unified/Split rendering + paragraph pick-merge:
//   [{kind:'equal',lines:[...]},
//    {kind:'change',a:[...],b:[...],pairs:[{a,b,aParts,bParts,tokenized}]}]
// aParts/bParts are token ops for one paired line (aParts keeps equal/delete,
// bParts keeps equal/insert) or null when the pair fell back to line level.
// Reconstruction: equal.lines + change.a joined == A lines; likewise B.
function diffRich(aText,bText){
  var edits=diffLines(aText,bText),segments=[],i=0;
  while(i<edits.length){
    if(edits[i].type==='equal'){
      var lines=[];
      while(i<edits.length&&edits[i].type==='equal'){lines.push(edits[i].value);i++;}
      segments.push({kind:'equal',lines:lines});
    }else{
      var dels=[],inss=[];
      while(i<edits.length&&edits[i].type!=='equal'){
        if(edits[i].type==='delete')dels.push(edits[i].value);else inss.push(edits[i].value);
        i++;
      }
      var pairs=[],n=Math.min(dels.length,inss.length);
      for(var p=0;p<n;p++){
        var td=diffTokens(dels[p],inss[p]);
        var aParts=null,bParts=null;
        if(td.tokenized){
          aParts=[];bParts=[];
          for(var q=0;q<td.ops.length;q++){
            var op=td.ops[q];
            if(op.type!=='insert')aParts.push(op);
            if(op.type!=='delete')bParts.push(op);
          }
        }
        pairs.push({a:dels[p],b:inss[p],aParts:aParts,bParts:bParts,tokenized:td.tokenized});
      }
      segments.push({kind:'change',a:dels,b:inss,pairs:pairs});
    }
  }
  return segments;
}
root.NovelForgeDiff={diffLines:diffLines,diffRich:diffRich,diffTokens:diffTokens,tokenize:tokenize,MAX_MYERS_STEPS:MAX_MYERS_STEPS,MAX_TOKEN_STEPS:MAX_TOKEN_STEPS};
})(typeof window!=='undefined'?window:globalThis);