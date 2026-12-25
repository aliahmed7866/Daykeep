import java.awt.image.BufferedImage;
import java.io.File;
import javax.imageio.ImageIO;

/** Check the pixels Android actually displays, independently of its accessibility tree. */
class CheckAgenda {
    public static void main(String[] args) throws Exception {
        BufferedImage shot = ImageIO.read(new File(args[0]));
        int width=shot.getWidth(), height=shot.getHeight(), count=0, sampled=0;
        for(int y=height/20; y<height/2; y+=5){
            for(int x=width/15; x<width-width/15; x+=5){
                int rgb=shot.getRGB(x,y);
                int r=(rgb>>16)&255, g=(rgb>>8)&255, b=rgb&255;
                if(r<55 && g>38 && g<115 && g-r>19 && Math.abs(g-b)<28) count++;
                sampled++;
            }
        }
        int permille=count*1000/sampled;
        System.out.println("Agenda colour coverage per thousand samples = "+permille);
        if (permille<45) System.exit(1);
    }
}
