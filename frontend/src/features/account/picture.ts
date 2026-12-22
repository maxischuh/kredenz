import {ApiError} from '../../api/client';

/** The largest centered square of an image. */
export function centerSquare(width:number,height:number){
  const side=Math.min(width,height);
  return {x:(width-side)/2,y:(height-side)/2,side};
}
/** Scales a photo down before the upload: phone photos exceed the request limit, and the server keeps only a small square. */
export async function squarePicture(file:Blob,size=512):Promise<Blob>{
  let source:ImageBitmap;
  try{source=await createImageBitmap(file);}catch{throw new ApiError(0,'INVALID_PICTURE');}
  try{
    const canvas=document.createElement('canvas');canvas.width=canvas.height=size;
    const context=canvas.getContext('2d');
    if(!context)throw new ApiError(0,'INVALID_PICTURE');
    const {x,y,side}=centerSquare(source.width,source.height);
    context.fillStyle='#fff';context.fillRect(0,0,size,size);
    context.imageSmoothingQuality='high';context.drawImage(source,x,y,side,side,0,0,size,size);
    return await new Promise((resolve,reject)=>canvas.toBlob(blob=>blob?resolve(blob):reject(new ApiError(0,'INVALID_PICTURE')),'image/jpeg',.9));
  }finally{source.close();}
}
