import {useState} from 'react';
import type {components} from '../../api/schema';

export type AvatarColor=components['schemas']['AvatarInput']['color'];
export type Person=components['schemas']['MemberResult'];
export const initial=(login:string)=>[...login][0]?.toLocaleUpperCase()??'';
/** Where housemates find each other's picture. The own one has a shorter address. */
export const pictureOf=(household:string,{membership_id,avatar}:Person)=>avatar.picture_id&&`/api/v1/households/${household}/members/${membership_id}/picture?v=${avatar.picture_id}`;
export const avatarColors=['orange','green','teal','blue','purple','pink','red','gray'] as const satisfies readonly AvatarColor[];
type Props={login:string;color?:AvatarColor;pictureId?:string|null;large?:boolean};

/** Decorative: the username stands next to it or in the text of its link. Without a loadable picture, as when offline, the initial shows. */
export function Avatar({login,color='orange',pictureId=null,large=false}:Props){
  const [failed,setFailed]=useState<string|null>(null);
  return <span className={'avatar'+(large?' large':'')} data-color={color} aria-hidden="true">
    {pictureId&&pictureId!==failed?<img src={'/api/v1/me/avatar/picture?v='+pictureId} alt="" onError={()=>setFailed(pictureId)}/>:initial(login)}
  </span>;
}
