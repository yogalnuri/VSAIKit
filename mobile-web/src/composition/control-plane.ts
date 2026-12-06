import { MobileControlPlane } from '@/application/control-plane';
import { httpControlPlane } from '@/infrastructure/control-plane-api';

export const mobileControlPlane = new MobileControlPlane(httpControlPlane);
