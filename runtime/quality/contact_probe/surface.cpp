#include <cmath>
#include <algorithm>
using namespace std;
struct P{float x,y,z;P operator-(P b)const{return{x-b.x,y-b.y,z-b.z};}float dot(P b)const{return x*b.x+y*b.y+z*b.z;}P cross(P b)const{return{y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}};
struct T{P a,b,c;};
bool cut(P a,P b,T f){
 P d=b-a,e=f.b-f.a,h=f.c-f.a,p=d.cross(h),s=a-f.a,q=s.cross(e);
 float det=p.dot(e);if(abs(det)<1e-12)return false;
 float u=s.dot(p)/det,v=d.dot(q)/det,t=h.dot(q)/det;
 return u>1e-4&&v>1e-4&&u+v<.9999&&t>1e-4&&t<.9999;
}
bool test(T f,T g){return cut(f.a,f.b,g)||cut(f.b,f.c,g)||cut(f.c,f.a,g);}
#include <vector>
#include <numeric>
#include <array>
struct Face {int a,b,c;};
struct Box{
 float lo[3],hi[3];
 void reset(){for(int i=0;i<3;i++){lo[i]=1e8;hi[i]=-1e8;}}
 void add(P p){float v[]={p.x,p.y,p.z};for(int i=0;i<3;i++){lo[i]=min(lo[i],v[i]);hi[i]=max(hi[i],v[i]);}}
 void add(Box b){for(int i=0;i<3;i++){lo[i]=min(lo[i],b.lo[i]);hi[i]=max(hi[i],b.hi[i]);}}
 bool overlap(const Box &b)const{for(int i=0;i<3;i++)if(hi[i]<b.lo[i]||lo[i]>b.hi[i])return false;return true;}
};
struct Node{Box b;int start,end,left=-1,right=-1;};
struct Tree{
 vector<Node> nodes;vector<int> idx;vector<Box> bb;vector<T> faces;Face *ids;
 Tree(P* v,Face* f,int n):idx(n),bb(n),faces(n),ids(f){
  iota(idx.begin(),idx.end(),0);nodes.reserve(2*n);update(v);build(0,n);
 }
 int build(int a,int b){
  int at=nodes.size();nodes.push_back(Node{});Node &q=nodes[at];q.start=a;q.end=b;q.b.reset();
  for(int k=a;k<b;k++)q.b.add(bb[idx[k]]);
  if(b-a>5){
   int u=0;for(int k=1;k<3;k++)if(q.b.hi[k]-q.b.lo[k]>q.b.hi[u]-q.b.lo[u])u=k;
   int m=(a+b)/2;
   nth_element(idx.begin()+a,idx.begin()+m,idx.begin()+b,[&](int i,int j){return bb[i].lo[u]+bb[i].hi[u]<bb[j].lo[u]+bb[j].hi[u];});
   q.left=build(a,m);q.right=build(m,b);
  }return at;
 }
 void update(P* v){
  for(int i=0;i<(int)idx.size();i++){
   Face f=ids[i];T t={v[f.a],v[f.b],v[f.c]};faces[i]=t;
   bb[i].reset();bb[i].add(t.a);bb[i].add(t.b);bb[i].add(t.c);
  }
  for(int i=int(nodes.size())-1;i>=0;i--){
   auto &q=nodes[i];q.b.reset();
   if(q.left>=0){q.b.add(nodes[q.left].b);q.b.add(nodes[q.right].b);}
   else for(int k=q.start;k<q.end;k++)q.b.add(bb[idx[k]]);
  }
 }
};
void pairs(Tree &x,int i,Tree &y,int j,int*out){
 const Node &a=x.nodes[i],&b=y.nodes[j];
 if(!a.b.overlap(b.b))return;
 if(&x==&y&&i==j&&a.left>=0){
  pairs(x,a.left,x,a.left,out);pairs(x,a.left,x,a.right,out);pairs(x,a.right,x,a.right,out);return;
 }
 if(a.left>=0&&a.end-a.start>=b.end-b.start){pairs(x,a.left,y,j,out);pairs(x,a.right,y,j,out);return;}
 if(b.left>=0){pairs(x,i,y,b.left,out);pairs(x,i,y,b.right,out);return;}
 for(int k=a.start;k<a.end;k++)for(int l=b.start;l<b.end;l++){
  if(&x==&y&&i==j&&k>=l)continue;
  int u=x.idx[k],v=y.idx[l];if(!x.bb[u].overlap(y.bb[v]))continue;
  Face r=x.ids[u],s=y.ids[v];
  if(r.a==s.a||r.a==s.b||r.a==s.c||r.b==s.a||r.b==s.b||r.b==s.c||r.c==s.a||r.c==s.b||r.c==s.c)continue;
  T f=x.faces[u],g=y.faces[v];
  if(test(f,g)||test(g,f)){if(!out[0]){out[1]=u;out[2]=v;}out[0]++;}
 }
}
extern "C" void scan(P* v,int n,int frames,Face* skin,int ns,Face* cloth,int nc,int*out){
 Tree a(v,skin,ns),b(v,cloth,nc);
 for(int i=0;i<frames;i++,v+=n,out+=9){
  a.update(v);b.update(v);
  pairs(a,0,a,0,out);pairs(a,0,b,0,out+3);pairs(b,0,b,0,out+6);
 }
}
