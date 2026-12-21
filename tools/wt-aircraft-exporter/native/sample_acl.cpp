#include <acl/core/compressed_tracks.h>
#include <acl/decompression/decompress.h>
#include <acl/core/track_writer.h>
#include <rtm/math.h>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <fstream>
#include <iterator>
struct writer : public acl::track_writer {
  static constexpr acl::default_sub_track_mode get_default_scale_mode(){return acl::default_sub_track_mode::constant;}
  void write_rotation(uint32_t i, rtm::quatf_arg0 q){
    printf("R %u %.9g %.9g %.9g %.9g\n",i,float(rtm::quat_get_x(q)),float(rtm::quat_get_y(q)),float(rtm::quat_get_z(q)),float(rtm::quat_get_w(q)));
  }
  void write_translation(uint32_t i, rtm::vector4f_arg0 v){
    printf("P %u %.9g %.9g %.9g\n",i,float(rtm::vector_get_x(v)),float(rtm::vector_get_y(v)),float(rtm::vector_get_z(v)));
  }
  void write_scale(uint32_t i, rtm::vector4f_arg0 v){
    printf("S %u %.9g %.9g %.9g\n",i,float(rtm::vector_get_x(v)),float(rtm::vector_get_y(v)),float(rtm::vector_get_z(v)));
  }
};
int main(int argc,char**argv){
  if(argc<2)return 1;
  std::ifstream f(argv[1],std::ios::binary);
  std::vector<char> bytes((std::istreambuf_iterator<char>(f)),{});
  auto* tracks=acl::make_compressed_tracks(bytes.data());
  if(!tracks || tracks->is_valid(true).any()){fprintf(stderr,"Invalid ACL data\n");return 2;}
  acl::decompression_context<acl::default_transform_decompression_settings> ctx;
  if(!ctx.initialize(*tracks))return 3;
  fprintf(stderr,"ACL tracks=%u samples=%u duration=%.9g rate=%.9g\n",tracks->get_num_tracks(),tracks->get_num_samples_per_track(),tracks->get_duration(),tracks->get_sample_rate());
  writer w;
  for(int frame=0;frame<=100;frame++){
    float t=float(frame)/30.0f;
    printf("FRAME %d %.9g\n",frame,t);
    ctx.seek(t,acl::sample_rounding_policy::none);
    ctx.decompress_tracks(w);
  }
}
