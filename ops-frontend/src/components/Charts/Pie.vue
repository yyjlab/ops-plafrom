<template>
  <div :id="id" :class="className" :style="{height:height,width:width}" />
</template>

<script>
import * as echarts from 'echarts'
// import echarts from 'echarts'
import resize from './mixins/resize'

export default {
  mixins: [resize],
  props: {
    className: {
      type: String,
      default: 'chart'
    },
    id: {
      type: String,
      default: 'chart'
    },
    width: {
      type: String,
      default: '200px'
    },
    height: {
      type: String,
      default: '200px'
    },
    title: {
      type: String,
      default: '默认标题'
    },
    labels: {
      type: Array,
      default: function() { return [] }
    },
    values: {
      type: Array,
      default: function() { return [] }
    }
  },
  data() {
    return {
      chart: null
    }
  },
  watch: {
    values: {
      // deep: true,
      handler(val) { this.initChart() }
    }
  },
  mounted() {
    this.initChart()
  },
  beforeDestroy() {
    if (!this.chart) {
      return
    }
    this.chart.dispose()
    this.chart = null
  },
  methods: {
    initChart() {
      // https://github.com/apache/echarts/issues/5920
      // dom 已经实例化过了，返回的是之前的实例，可以先 dispose 再重新实例化
      if (this.chart) {
        this.chart.dispose()
      }
      this.chart = echarts.init(document.getElementById(this.id))
      const option = {
        title: {
          text: this.title,
          left: 'center'
        },
        legend: {
          top: '10%',
          left: 'left',
          orient: 'vertical'
        },
        tooltip: {
        },
        series: [
          {
            type: 'pie',
            data: [],
            center: ['65%', '50%'],
            label: {
              show: false
            }
          }
        ]
      }
      this.labels.forEach((column, index) => {
        // if (index > 0) {
        option.series[0].data.push({
          value: this.values[index],
          name: column
        })
        // }
      })
      this.chart.setOption(option)
      this.chart.on('click', (params) => {
        // console.log('params =', params)
        this.$emit('itemClick', params)
      })
    }
  }
}
</script>
