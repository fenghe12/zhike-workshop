"""PyTorch flash SDPA on a single CUDA device with independent sequences."""
import torch
from torch.nn.attention import sdpa_kernel,SDPBackend

def attention(q,k,v,dropout_p=0.,softmax_scale=None):
    with sdpa_kernel([SDPBackend.FLASH_ATTENTION, SDPBackend.EFFICIENT_ATTENTION, SDPBackend.MATH]):
        x=torch.nn.functional.scaled_dot_product_attention(
            q.transpose(1,2),k.transpose(1,2),v.transpose(1,2),dropout_p=dropout_p,scale=softmax_scale)
    return x.transpose(1,2)

def variable_attention(q,k,v,cu_seqlens_q,cu_seqlens_k,max_seqlen_q,max_seqlen_k):
    a,b=cu_seqlens_q.tolist(),cu_seqlens_k.tolist()
    if len(a)!=len(b):raise ValueError('Unpaired attention sequences')
    return torch.cat([attention(q[None,i:j],k[None,u:w],v[None,u:w])[0]
                      for i,j,u,w in zip(a,a[1:],b,b[1:])],dim=0)
