#!/usr/bin/env python3
import os
import torch
import torch.nn as nn
import numpy as np
from scipy.optimize import fsolve
from scipy.interpolate import griddata
import argparse
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.colors as mc
import matplotlib.ticker as ticker

HERE = os.path.dirname(os.path.abspath(__file__))

def plotStreamLine(ax,topo,vardata,title,rtitle,ltitle,vmax=7.0):
    ny,nx=topo.shape
    xx,yy=np.meshgrid(np.arange(nx),np.arange(ny))
    ax.contour(topo,levels=[0.05,],colors=['k'])
    #ax.contour(topo,levels=[0.05,0.2],colors=['k'])
    ws=np.sqrt(vardata[0,:,:]**2+vardata[1,:,:]**2)
    #print(ws.min(),ws.max())
    strm=ax.streamplot(xx,yy,vardata[0,:,:],vardata[1,:,:],
            color=ws,cmap='YlGnBu',norm=mc.Normalize(vmin=0.0,vmax=vmax),density=0.6,linewidth=2.2,arrowsize=2,zorder=3)
    #ax.plot([xstart,xend,xend,xstart,xstart],[ystart,ystart,yend,yend,ystart],lw=2,ls='--')
    ax.set_xlim(0,nx)
    ax.set_ylim(0,ny)
    ax.xaxis.set_major_locator(ticker.NullLocator())
    ax.yaxis.set_major_locator(ticker.NullLocator())
    ax.set_title(rtitle,fontsize=10,loc='right')
    ax.set_title(ltitle,fontsize=10,loc='left')
    ax.set_title(title,fontsize=25,loc='center')
    return strm

class Reshape(nn.Module):
  def __init__(self, *args):
    super().__init__()
    self.shape = args

  def forward(self, x):
    return x.view(self.shape)

class Encoder(nn.Module):

  def __init__(self,num_input_channels,latent_dim,act_fn,c_hid):
    """
    Inputs:
    -num_input_channels : Number of input channels of the image. For CIFAR, this parameter is 3
    -base_channel_size : Number of channels we use in the first convolutional layers. Deeper layers might use a duplicate of it.
    -latent_dim : Dimensionality of latent representation z
    -act_fn : Activation function used throughout the encoder network
    """
    super().__init__()
    #input should be (2,64,64) downsampled from (2,316,316)
    self.net = nn.Sequential(
      #input should be (2,64,64) downsampled from (2,316,316)
      nn.Conv2d(num_input_channels,c_hid*4,kernel_size=3,stride=1,padding=1), #64x64
      act_fn(),
      nn.Conv2d(c_hid*4,c_hid*8,kernel_size=5,stride=1,padding=2), #64x64
      nn.MaxPool2d(kernel_size=2), #32x32
      act_fn(),
      nn.Conv2d(c_hid*8,c_hid*16,kernel_size=3,stride=1,padding=1), #32x32
      act_fn(),
      nn.Conv2d(c_hid*16,c_hid*32,kernel_size=5,stride=1,padding=2), #32x32
      nn.MaxPool2d(kernel_size=2), #16x16
      act_fn(),
      nn.Conv2d(c_hid*32,c_hid*64,kernel_size=3,stride=1,padding=1), #16x16
      act_fn(),
      nn.Conv2d(c_hid*64,c_hid*128,kernel_size=5,stride=1,padding=2), #16x16
      nn.MaxPool2d(kernel_size=2), #8x8
      act_fn(),
      nn.Flatten(),
      nn.Linear(8*8*c_hid*128, 64),

    )
  def forward(self, x):
    return self.net(x)

class Decoder(nn.Module):

  def __init__(self,num_input_channels,latent_dim,act_fn,c_hid):
    """
    Inputs:
    -num_input_channels : Number of channels of the image to reconstruct. For CIFAR, this parameter is 3
    -base_channel_size : Number of channels we use in the last convolutional layers. Early layers might use a duplicate of it.
    -latent_dim : Dimensionality of latent representation z
    -act_fn : Activation function used throughout the decoder network
    """
    super().__init__()

    self.net = nn.Sequential(
      #encoder compress (2,64,64) into (2,c_hid*128,8,8)
      nn.Linear(64,8*8*c_hid*128),
      Reshape(-1, c_hid*128, 8, 8),
      nn.Upsample(scale_factor=2), #16x16
      nn.ConvTranspose2d(c_hid*128, c_hid*64, kernel_size=5, stride=1,padding=2), #16x16
      act_fn(),
      nn.ConvTranspose2d(c_hid*64, c_hid*32, kernel_size=3, stride=1, padding=1), #16x16
      act_fn(),
      nn.Upsample(scale_factor=2), #32x32
      nn.ConvTranspose2d(c_hid*32, c_hid*16, kernel_size=5, stride=1,padding=2), #32x32
      act_fn(),
      nn.ConvTranspose2d(c_hid*16, c_hid*8, kernel_size=3, stride=1, padding=1), #32x32
      act_fn(),
      nn.Upsample(scale_factor=2), #64x64
      nn.ConvTranspose2d(c_hid*8, c_hid*4, kernel_size=5, stride=1,padding=2), #64x64
      act_fn(),
      nn.ConvTranspose2d(c_hid*4, num_input_channels, kernel_size=3, stride=1, padding=1), #64x64

    )

  def forward(self, x):
    return self.net(x)

class variationalAutoEncoder(nn.Module):
  def __init__(self, num_input_channels,latent_dim,act_fn,c_hid=2):
    super(variationalAutoEncoder, self).__init__()
    # Encoder
    self.encoder = Encoder(num_input_channels,latent_dim,act_fn,c_hid)
    # Decoder
    self.decoder = Decoder(num_input_channels,latent_dim,act_fn,c_hid)
    self.fc1 = nn.Linear(64, latent_dim)
    self.fc2 = nn.Linear(64, latent_dim)
    self.fc3 = nn.Linear(latent_dim, 64)

  def reparameterize(self, mu, logvar, sample=True):
    if not sample:
      return mu
    std = torch.exp(0.5*logvar) # standard deviation
    eps = torch.randn_like(std) # `randn_like` as we need the same size
    sample = mu + (eps * std) # sampling as if coming from the input spac

    #std = logvar.mul(0.5).exp_()
    #esp = torch.randn(*mu.size()).to(device)
    #z = mu + std * esp
    #return z
    return sample

  def bottleneck(self, h, sample=True):
    mu, logvar = self.fc1(h), self.fc2(h)
    z = self.reparameterize(mu, logvar, sample=sample)
    return z, mu, logvar

  def encode(self, x, sample=True):
    h = self.encoder(x)
    z, mu, logvar = self.bottleneck(h, sample=sample)
    return z, mu, logvar

  def decode(self, z):
    z = self.fc3(z)
    z = self.decoder(z)
    return z

  def forward(self, x, sample=True):
    z, mu, logvar = self.encode(x, sample=sample)
    z = self.decode(z)
    return z, mu, logvar


[a,b,x0,y0]=[0.11696014, 1.34498542, 6.34736618, -0.13065033]
[a0,a1,wd0]=[2.21418044, 1.69780444, 97.58704817]

def ws_h(x, y):
    return a * (x - x0)**2 + b * (y - y0)**2

def wd_h(x, y):
    return a1*np.arctan(y/(x-a0))/np.pi*180+wd0

def wind2xy(wd,ws):
    def equations(vars):
        x, y = vars
        alpha=np.tan((wd-wd0)*np.pi/180/a1)
        eq1 = x-a0-y/alpha
        eq2 = a*(x-x0)**2+b*(y-y0)**2-ws
        return [eq1, eq2]

    x, y =  fsolve(equations, (2.1, 0))
    return x,y

if __name__=='__main__':
    #local circulation
    #get lat/lon for interpolate generated 10-km flow into 2-km resolution
    (xstart,xend,ystart,yend)=(18,338,133,453)
    lonTW=np.load(os.path.join(HERE,'tw_s_lon.npy'))[xstart:xend]
    latTW=np.load(os.path.join(HERE,'tw_s_lat.npy'))[ystart:yend]
    topo=np.load(os.path.join(HERE,'topodata.npy'))[ystart:yend,xstart:xend]
    step=5
    lon_flow=lonTW[::step]
    lat_flow=latTW[::step]
    xx_TW,yy_TW=np.meshgrid(lonTW, latTW)
    xx_flow,yy_flow=np.meshgrid(lon_flow, lat_flow)

    #load AI-TaiwanVVM model
    thd=9
    device = torch.device("cpu")
    # Load model
    model_ae = torch.load(os.path.join(HERE,'leevortex.vae64x64_ldim2_b0.0100_1125_t6to54_seed3_norm9.pth'),\
                          weights_only=False,map_location=torch.device('cpu'))
    model_ae.eval()

    #setup arg
    parser = argparse.ArgumentParser(description="generate local circulation by upstream WD/WS")
    parser.add_argument("--label", type=str, required=True, help="Label for saving output")
    parser.add_argument("--outdir", type=str, default=os.path.join(HERE,'output'), help="Directory for saving output")
    parser.add_argument("--WS", type=float, required=True, help="Upstream wind speed in m/s")
    parser.add_argument("--WD", type=float, required=True, help="Upstream wind direction in degree")

    parser.add_argument("--plot", action="store_true", help="Also save a streamline PNG")
    args = parser.parse_args()
    os.makedirs(args.outdir, exist_ok=True)

    x_temp,y_temp=wind2xy(args.WD,args.WS)
    local_flow=model_ae.decode(torch.Tensor([x_temp,y_temp]).to(device)).detach().cpu().squeeze().numpy()*thd
    #interpolate to 2km
    u=griddata((xx_flow.flatten(),yy_flow.flatten()),local_flow[0,:,:].flatten(),\
                (xx_TW,yy_TW),method='cubic')
    u_near=griddata((xx_flow.flatten(),yy_flow.flatten()),local_flow[0,:,:].flatten(),\
                (xx_TW,yy_TW),method='nearest')
    u=np.where(np.isnan(u),u_near,u)
    v=griddata((xx_flow.flatten(),yy_flow.flatten()),local_flow[1,:,:].flatten(),\
                (xx_TW,yy_TW),method='cubic')
    v_near=griddata((xx_flow.flatten(),yy_flow.flatten()),local_flow[1,:,:].flatten(),\
                (xx_TW,yy_TW),method='nearest')
    v=np.where(np.isnan(v),v_near,v)
    local_flow_2km=np.array([u,v])

    np.save(f'{args.outdir}/local_flow.{args.label}.npy',local_flow_2km)
    print('latent', x_temp, y_temp, 'shape', local_flow_2km.shape,
          'NaN', int(np.isnan(local_flow_2km).sum()))

    if args.plot:
        fig, ax = plt.subplots(figsize=(8, 8))
        strm = plotStreamLine(ax, topo, local_flow_2km, 'Local circulation',
                              f'WD {args.WD:.0f}°  WS {args.WS:.1f} m/s', args.label)
        fig.colorbar(strm.lines, ax=ax, shrink=0.7, label='wind speed (m/s)')
        fig.savefig(f'{args.outdir}/local_flow.{args.label}.png', dpi=120, bbox_inches='tight')

